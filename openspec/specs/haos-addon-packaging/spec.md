# HAOS Add-on Packaging

## Purpose

Define the repository structure and metadata required for the HA Supervisor to discover, validate, and install the heatpump-api as an add-on.

## Requirements

### Requirement: Repository is a valid HA add-on repository
The repository root SHALL contain a `repository.json` file with `name`, `url`, and `maintainer` fields so the HA Supervisor can register it as an add-on source.

#### Scenario: User adds repository in Supervisor
- **WHEN** a user adds the GitHub repository URL in the HA Supervisor add-on store
- **THEN** the Supervisor reads `repository.json`, displays the repository name, and lists the `heatpump-api` add-on as available to install

### Requirement: config.yaml passes Supervisor validation
The `heatpump-api/config.yaml` SHALL contain all fields required by the Supervisor: `name`, `version`, `slug`, `description`, `arch`, `startup`, `boot`, `url` (non-empty GitHub URL), `homeassistant` (minimum HA version), `options`, and `schema`. The `host` option SHALL be removed (internal concern; hardcoded to `0.0.0.0` in the app).

#### Scenario: Supervisor installs the add-on
- **WHEN** a user installs the add-on via the Supervisor UI
- **THEN** the Supervisor validates `config.yaml` without errors and starts the container with the user-supplied options injected into `/data/options.json`

#### Scenario: User omits the optional port option
- **WHEN** a user installs the add-on without setting the `port` option
- **THEN** the add-on starts on the default port 8765

### Requirement: config.yaml offers an optional request timeout
The `options` and `schema` blocks of `heatpump-api/config.yaml` SHALL include an optional `request_timeout` (typed `float?`) that sets the read/overall HTTP timeout in seconds for requests to the heatpump, defaulting to 15 when unset.

#### Scenario: User omits the optional request_timeout option
- **WHEN** a user installs the add-on without setting the `request_timeout` option
- **THEN** the add-on uses a default read/overall timeout of 15 seconds for heatpump requests

#### Scenario: User raises the request timeout for a slow device
- **WHEN** a user sets `request_timeout` to a larger value because their device is slow to respond
- **THEN** the Supervisor accepts the value and the service uses it as the read/overall timeout for heatpump requests

### Requirement: config.yaml lists only supported architectures
The `arch` list in `heatpump-api/config.yaml` SHALL contain only currently-supported architectures (`aarch64`, `amd64`) and SHALL NOT include values the Supervisor has deprecated, such as `armv7`.

#### Scenario: Supervisor reads the manifest without deprecated-arch warnings
- **WHEN** the Supervisor reads `heatpump-api/config.yaml`
- **THEN** it does not log a deprecated-architecture warning because `arch` lists only `aarch64` and `amd64`

### Requirement: Repository may contain non-add-on config.yaml files
The Supervisor SHALL be expected to log a benign "Invalid app config" warning for non-add-on `config.yaml` files; it has no functional impact, and add-on discovery, version detection, and installation SHALL continue to work correctly.
It recursively searches the registered repository for `config.yaml` files and attempts to parse each as an add-on config, and the add-on shares its repository with project tooling (OpenSpec, whose configuration lives at the fixed path `openspec/config.yaml`).

#### Scenario: Supervisor encounters a non-add-on config.yaml
- **WHEN** the Supervisor scans the repository and reads `openspec/config.yaml` (which is not an add-on config)
- **THEN** it logs an "Invalid app config" warning for that file and still discovers the `heatpump-api` add-on and its latest version correctly

### Requirement: Add-on documentation is displayed in the Supervisor UI
The `heatpump-api/` directory SHALL contain a `DOCS.md` file. The Supervisor displays this file on the add-on's documentation tab.

#### Scenario: User opens the add-on documentation tab
- **WHEN** a user navigates to the add-on page in the Supervisor and clicks the Documentation tab
- **THEN** the content of `DOCS.md` is rendered, including: prerequisites, configuration option descriptions, a note about build time on first install, and a pointer to the HA sensor configuration guide

### Requirement: A version changelog exists
The `heatpump-api/` directory SHALL contain a `CHANGELOG.md` with an entry for the initial version (0.1.0) describing the capabilities present at that release.

#### Scenario: User checks the add-on changelog
- **WHEN** a user views `CHANGELOG.md`
- **THEN** they see at minimum one version entry with a date and a summary of features

### Requirement: Add-on image assets are present
The `heatpump-api/` directory SHALL contain `icon.png` (256×256 px) and `logo.png` (250×100 px). The Supervisor uses these in the add-on store listing.

#### Scenario: Add-on appears in the Supervisor store
- **WHEN** the add-on is listed in the Supervisor
- **THEN** it displays its icon and logo rather than the generic placeholder
