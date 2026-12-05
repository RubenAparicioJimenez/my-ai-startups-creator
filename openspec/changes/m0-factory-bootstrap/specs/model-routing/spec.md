# Spec Delta: model-routing

## Purpose

Route each LLM completion request to one of three capability tiers and keep answering when a free endpoint rate-limits, by falling back to the next deployment of the same tier.

## ADDED Requirements

### Requirement: Three fixed tiers
The router SHALL accept exactly three tier names: `fast`, `code` and `reasoning`. Each tier SHALL map to an ordered, non-empty list of model deployments defined in configuration. A request for any other tier name SHALL fail before any provider is called.

#### Scenario: Request for a configured tier
- **GIVEN** a valid configuration whose `code` tier lists deployments A then B
- **WHEN** a caller requests a completion on tier `code` and A answers successfully
- **THEN** the router returns A's completion and calls no other deployment

#### Scenario: Request for an unknown tier
- **WHEN** a caller requests a completion on tier `turbo`
- **THEN** the router fails with an error that lists the valid tier names
- **AND** no provider is called

### Requirement: Configuration file with path override
The router SHALL load its tiers from a YAML file at `orchestrator/config/models.yaml`, or from the path in the environment variable `FACTORY_MODELS_CONFIG` when it is set. Loading SHALL fail with an error naming the problem when the file is missing or malformed, when a tier is missing or empty, or when the file contains unknown keys.

#### Scenario: Default path
- **GIVEN** `FACTORY_MODELS_CONFIG` is unset
- **WHEN** the configuration is loaded
- **THEN** it is read from `orchestrator/config/models.yaml`

#### Scenario: Override path
- **GIVEN** `FACTORY_MODELS_CONFIG` points to another valid YAML file
- **WHEN** the configuration is loaded
- **THEN** it is read from that file

#### Scenario: Empty tier
- **WHEN** a configuration file defines `reasoning` with an empty deployment list
- **THEN** loading fails with an error that names the `reasoning` tier

### Requirement: Credentials only from the environment
A deployment that needs an API key SHALL name the environment variable holding it; the configuration file SHALL NOT contain key values. When the router tries a deployment whose named variable is unset or empty, it SHALL fail with an error naming that variable, without calling the provider. A deployment that names no variable SHALL be called without a key.

#### Scenario: Missing key
- **GIVEN** deployment A names `GROQ_API_KEY` and that variable is unset
- **WHEN** the router tries deployment A
- **THEN** it fails with an error that names `GROQ_API_KEY`
- **AND** the provider is not called

#### Scenario: Keyless local deployment
- **GIVEN** deployment B names no key variable
- **WHEN** the router tries deployment B
- **THEN** it calls B without an API key

### Requirement: Fallback on HTTP 429
When a deployment answers with HTTP 429 (rate limited), the router SHALL send the same request to the next deployment of the same tier, in configured order, without waiting. It SHALL NOT fall back to a different tier.

#### Scenario: First deployment rate-limited
- **GIVEN** the `fast` tier lists deployments A then B
- **WHEN** A answers HTTP 429 and B answers successfully
- **THEN** the router returns B's completion

#### Scenario: No cross-tier fallback
- **GIVEN** every deployment of the `fast` tier answers HTTP 429
- **WHEN** a caller requests a completion on tier `fast`
- **THEN** no deployment of the `code` or `reasoning` tier is called

### Requirement: Tier exhaustion error
When every deployment of the requested tier answers HTTP 429, the router SHALL fail with a rate-limit-exhausted error that names the tier and lists the deployments it tried, in order.

#### Scenario: All deployments rate-limited
- **GIVEN** the `code` tier lists deployments A then B
- **WHEN** both answer HTTP 429
- **THEN** the router fails with a rate-limit-exhausted error naming tier `code` and listing A then B

### Requirement: Other errors do not trigger fallback
Any provider error other than HTTP 429, including authentication errors, other 4xx and 5xx responses, timeouts and connection failures, SHALL propagate to the caller immediately without trying another deployment.

#### Scenario: Authentication error
- **GIVEN** the `code` tier lists deployments A then B
- **WHEN** A answers HTTP 401
- **THEN** the router fails with A's error
- **AND** B is not called

### Requirement: Served deployment is reported
Each successful completion SHALL report which deployment produced it, and each fallback SHALL emit a warning log entry naming the tier, the rate-limited deployment and the next deployment tried.

#### Scenario: Completion after a fallback
- **GIVEN** the `fast` tier lists deployments A then B
- **WHEN** A answers HTTP 429 and B answers successfully
- **THEN** the completion reports deployment B
- **AND** one warning log entry names tier `fast`, deployment A and deployment B
