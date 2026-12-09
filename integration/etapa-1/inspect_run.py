"""Reuse B6's host-side guards before any DB job can start."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'services/identity-service/integration'))
from check_compose import VOLUMES, docker, validate_container, validate_volume

project = 'etapa1-' + os.environ['IDENTITY_B6_RUN_ID']
network = json.loads(docker('network', 'inspect', project + '_isolated'))[0]
if (not network['Internal'] or network['Driver'] != 'bridge' or network['Containers']
        or network['Labels']['com.docker.compose.project'] != project):
    raise SystemExit('expected fresh isolated network')
for key in VOLUMES:
    validate_volume(json.loads(docker('volume', 'inspect', project + '_' + key))[0], project)
for service in ('prepare', 'postgres-integration', 'setup', 'identity'):
    ref = 'postgres:17' if service == 'postgres-integration' else os.environ['IDENTITY_B6_IMAGE']
    image = docker('image', 'inspect', '--format', '{{.Id}}', ref).strip()
    container = json.loads(docker('container', 'inspect', project + '-' + service + '-1'))[0]
    validate_container(container, project, image, network['Id'])
print('PASS B6 isolation and tmpfs inspection')
