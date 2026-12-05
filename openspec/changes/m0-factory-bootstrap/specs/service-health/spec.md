# Spec Delta: service-health

## Purpose

Let operators and other factory components check that the `core/` service is running and which version of it is answering.

## ADDED Requirements

### Requirement: Health endpoint
`GET /health` SHALL return HTTP 200 with content type `application/json` and a body that conforms to `openspec/contracts/core/health.openapi.yaml`: `status` equal to `"ok"`, `service` equal to `"factory-core"` and `version` equal to the package version of the running build. The endpoint SHALL NOT depend on any other service.

#### Scenario: Service is running
- **GIVEN** the service is running build version `0.1.0`
- **WHEN** a client sends `GET /health`
- **THEN** the response status is 200 and the content type is `application/json`
- **AND** the body is `{"status":"ok","service":"factory-core","version":"0.1.0"}`

### Requirement: Method and path handling
A request to `/health` with `HEAD` SHALL receive HTTP 200 with the same headers as `GET` and no body, as RFC 9110 requires of a resource that supports `GET`. A request to `/health` with any method other than `GET` or `HEAD` SHALL receive HTTP 405. A request to any path the service does not define SHALL receive HTTP 404.

#### Scenario: HEAD request
- **WHEN** a client sends `HEAD /health`
- **THEN** the response status is 200 and the body is empty

#### Scenario: Wrong method
- **WHEN** a client sends `POST /health`
- **THEN** the response status is 405

#### Scenario: Unknown path
- **WHEN** a client sends `GET /does-not-exist`
- **THEN** the response status is 404

### Requirement: Bind address configuration
The service SHALL listen on the address in the environment variable `CORE_BIND_ADDR`, or on `127.0.0.1:8080` when the variable is unset. When the value is not a valid socket address, the service SHALL exit with a non-zero code and an error naming the variable, without starting to listen.

#### Scenario: Default address
- **GIVEN** `CORE_BIND_ADDR` is unset
- **WHEN** the service starts
- **THEN** it listens on `127.0.0.1:8080`

#### Scenario: Invalid address
- **GIVEN** `CORE_BIND_ADDR` is `not-an-address`
- **WHEN** the service starts
- **THEN** it exits with a non-zero code and an error naming `CORE_BIND_ADDR`
