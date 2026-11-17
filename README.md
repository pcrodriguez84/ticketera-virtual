# Ticketera Virtual

Trabajo práctico final de **Tópicos de Ingeniería de Software 2 — UNLP**.

## Objetivo

Desarrollar una plataforma para publicar eventos y vender entradas, aplicando arquitectura de microservicios, comunicación asíncrona y desarrollo guiado por especificaciones.

## Tecnologías del entorno

- Python 3.12
- Docker y Docker Compose
- PostgreSQL 17
- RabbitMQ 4
- Node.js 24
- OpenSpec 2.0.0
- OpenCode 1.19.5
- Visual Studio Code y Dev Containers

La arquitectura definitiva y los contratos entre servicios serán acordados por el equipo.

## 1. Requisitos previos

En Windows:

1. Instalar Git.
2. Instalar Visual Studio Code.
3. Instalar Docker Desktop con soporte para contenedores Linux mediante WSL2.
4. Instalar la extensión **Dev Containers** de Microsoft en VS Code.
5. Verificar que Docker Desktop esté funcionando.

## 2. Clonar el repositorio

Desde una terminal:

```bash
git clone https://github.com/pcrodriguez84/ticketera-virtual.git
cd ticketera-virtual
```

El repositorio es privado: cada integrante necesita tener acceso autorizado en GitHub.

## 3. Configurar variables de entorno

Copiar el archivo `.env.example` a `.env`.

En PowerShell:

```powershell
Copy-Item .env.example .env
```

En Linux:

```bash
cp .env.example .env
```

Editar `.env` y reemplazar las contraseñas de ejemplo por contraseñas propias.

**No subir `.env` al repositorio.**

## 4. Abrir el entorno de desarrollo

1. Abrir la carpeta del proyecto en VS Code.
2. Ejecutar **Dev Containers: Reopen in Container**.
3. Esperar a que Docker construya y prepare el entorno.
4. Abrir una terminal dentro del Dev Container.

La configuración utiliza Docker Compose para iniciar el entorno `dev`, PostgreSQL y RabbitMQ.

## 5. Verificar herramientas

Dentro del Dev Container:

```bash
python --version
opencode --version
openspec --version
```

Verificar la comunicación de red:

```bash
getent hosts postgres
getent hosts rabbitmq
```

## 6. API de demostración

El repositorio incluye una API de demostración que no representa todavía la arquitectura definitiva.

Para iniciarla, desde una terminal del equipo anfitrión con Docker disponible:

```bash
docker compose up -d --build demo-api
```

Una vez iniciada, comprobar:

`http://localhost:8000/health`

## 7. Organización del trabajo

- `main`: rama principal y estable.
- `feature/*`: ramas para desarrollar funcionalidades o infraestructura.
- Cada integrante trabaja en su propia rama.
- Los cambios se prueban localmente antes de proponer su incorporación.
- Los cambios compartidos se comunican al grupo.
- La integración a `main` se realiza después de revisar y verificar los cambios.

Se utilizarán OpenSpec y OpenCode para guiar el desarrollo mediante especificaciones.

## 8. Estado actual

La infraestructura inicial está preparada. Los microservicios definitivos, sus contratos OpenAPI, los eventos RabbitMQ y las pruebas de integración se definirán durante el desarrollo grupal.