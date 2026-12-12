"""Reuse B6's host-side guards before any DB job can start."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'services/identity-service/integration'))
from check_compose import VOLUMES, docker, validate_container, validate_volume

stage = sys.argv[1] if len(sys.argv) > 1 else 'etapa1'
if stage not in ('etapa1', 'etapa2'):
    raise SystemExit('unexpected stage')
project = stage + '-' + os.environ['IDENTITY_B6_RUN_ID']
web_port = os.environ.get('WEB_PORT', '8081')
if not web_port.isdecimal() or not 1 <= int(web_port) <= 65535:
    raise SystemExit('expected a valid WEB_PORT')
network = json.loads(docker('network', 'inspect', project + '_isolated'))[0]
if (not network['Internal'] or network['Driver'] != 'bridge' or network['Containers']
        or network['Labels']['com.docker.compose.project'] != project):
    raise SystemExit('expected fresh isolated network')
frontend = json.loads(docker('network', 'inspect', project + '_frontend'))[0]
if (frontend['Internal'] or frontend['Driver'] != 'bridge' or frontend['Containers']
        or frontend['Labels']['com.docker.compose.project'] != project):
    raise SystemExit('expected fresh frontend bridge network')
for key in VOLUMES:
    validate_volume(json.loads(docker('volume', 'inspect', project + '_' + key))[0], project)
for service in ('prepare', 'postgres-integration', 'setup', 'identity'):
    pg_image = 'pgvector/pgvector:0.8.1-pg17' if stage == 'etapa2' else 'postgres:17'
    ref = pg_image if service == 'postgres-integration' else os.environ['IDENTITY_B6_IMAGE']
    image = docker('image', 'inspect', '--format', '{{.Id}}', ref).strip()
    container = json.loads(docker('container', 'inspect', project + '-' + service + '-1'))[0]
    validate_container(container, project, image, network['Id'])

ids = docker(
    'container', 'ls', '-aq', '--filter',
    f'label=com.docker.compose.project={project}',
).split()
containers = json.loads(docker('container', 'inspect', *ids))
web_seen = False
required = {'assistant-service', 'assistant-migrate', 'catalog-redis'} if stage == 'etapa2' else set()
if stage == 'etapa2':
    cache = json.loads(docker('network', 'inspect', project + '_catalog_cache'))[0]
    if (not cache['Internal'] or cache['Driver'] != 'bridge' or cache['Containers']
            or cache['Labels']['com.docker.compose.project'] != project):
        raise SystemExit('expected fresh private cache network')
for container in containers:
    labels = container['Config'].get('Labels') or {}
    service = labels.get('com.docker.compose.service')
    required.discard(service)
    if labels.get('com.docker.compose.project') != project or container['State']['Running']:
        raise SystemExit('unexpected running or foreign integration container')
    attached = set(container['NetworkSettings']['Networks'])
    expected = {project + '_isolated'}
    if service == 'prepare':
        # B6 requires NetworkMode=none; Docker may list its null network here.
        attached.discard('none')
        expected = set()
    elif service == 'web':
        web_seen = True
        expected.add(project + '_frontend')
    elif stage == 'etapa2' and service == 'catalog-redis':
        expected = {project + '_catalog_cache'}
    elif stage == 'etapa2' and service == 'event-service':
        expected.add(project + '_catalog_cache')
    if attached != expected:
        raise SystemExit(f'unexpected networks for {service}')
    bindings = container['HostConfig'].get('PortBindings') or {}
    if service == 'web':
        expected_bindings = {
            '80/tcp': [{'HostIp': '127.0.0.1', 'HostPort': web_port}],
        }
        if bindings != expected_bindings:
            raise SystemExit('web must publish only its configured loopback port')
    elif bindings:
        raise SystemExit(f'internal service {service} must not publish ports')
if not web_seen or required:
    raise SystemExit('missing integration containers')
print('PASS B6 isolation and tmpfs inspection')
print(f'PASS frontend bridge; only web publishes 127.0.0.1:{web_port}')
