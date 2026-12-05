# Spec Delta: task-orchestration

## Purpose

Turn an OpenSpec `tasks.md` checklist into an ordered plan, assign each task a model tier, and execute the plan. In Milestone 0 execution is a dry run only: no model is called.

## ADDED Requirements

### Requirement: Tracked task parsing
The system SHALL read a `tasks.md` file and treat as a tracked task every line of the form `- [<marker>] <id> <description>`, where `<id>` is a dotted number such as `2.1`. A marker holding only `x` or `X`, with any surrounding spaces, SHALL mean done; any other marker SHALL mean pending. Each task SHALL record the nearest preceding `## ` heading as its group and its 1-based line number.

#### Scenario: Pending and done tasks
- **GIVEN** a file containing `- [ ] 1.1 Add parser` and `- [ x] 1.2 Add tests`
- **WHEN** the file is parsed
- **THEN** task `1.1` is pending and task `1.2` is done

#### Scenario: Group and line number
- **GIVEN** task `2.1` appears on line 9, below the heading `## 2. Health endpoint (rust-builder)`
- **WHEN** the file is parsed
- **THEN** task `2.1` has group `2. Health endpoint (rust-builder)` and line 9

#### Scenario: Unmarked tasks are treated as pending
- **GIVEN** a file containing `- [~] 3.1 Draft config` and `- [] 3.2 Load config`
- **WHEN** the file is parsed
- **THEN** both tasks are pending

### Requirement: Untracked lines are ignored
Lines that are not tracked tasks SHALL be ignored, including headings, prose, plain bullets (such as those under `## Workflow follow-up`) and checkbox lines without a dotted id.

#### Scenario: Workflow follow-up bullets
- **GIVEN** a file whose `## Workflow follow-up` section holds two plain bullets
- **WHEN** the file is parsed
- **THEN** neither bullet becomes a task

### Requirement: Tier assignment order
The system SHALL assign each tracked task exactly one tier, in this order: an explicit `[tier:<name>]` annotation in the description (case-insensitive, optional space after the colon); otherwise the first keyword rule that matches a whole word of the description; otherwise the tier `code`. Each assignment SHALL record its source: `annotation`, `keyword` or `default`.

#### Scenario: Explicit annotation wins
- **WHEN** a pending task reads `- [ ] 4.1 Document the router config [tier: reasoning]`
- **THEN** it is assigned tier `reasoning` with source `annotation`

#### Scenario: Keyword rule
- **WHEN** a pending task reads `- [ ] 4.2 Decide the retry policy`
- **THEN** it is assigned tier `reasoning` with source `keyword`

#### Scenario: Default tier
- **WHEN** a pending task reads `- [ ] 4.3 Promote the contract file`
- **THEN** it is assigned tier `code` with source `default`

### Requirement: Invalid annotations stop the run before execution
When any task carries a `[tier:<name>]` annotation whose name is not `fast`, `code` or `reasoning`, the run SHALL fail before executing any task, with an error naming the task id, the line number and the invalid tier.

#### Scenario: Unknown tier annotation
- **GIVEN** task `5.2` on line 14 reads `- [ ] 5.2 Wire the CLI [tier:turbo]`
- **WHEN** a run starts on that file
- **THEN** the run fails with an error naming task `5.2`, line 14 and tier `turbo`
- **AND** no task is executed

### Requirement: Dry-run execution
In dry-run mode the system SHALL process pending tasks in file order and produce, for each, a result with status `simulated`, its tier and the model of the first deployment configured for that tier. A dry run SHALL NOT call any model endpoint or require any API key. Done tasks SHALL get status `skipped` and SHALL NOT be executed.

#### Scenario: Dry run without credentials
- **GIVEN** a valid models configuration and no API key variables set
- **WHEN** a dry run executes a file with three pending tasks
- **THEN** each task gets status `simulated`, its tier and its planned model
- **AND** no model endpoint is called

#### Scenario: Done task skipped
- **GIVEN** a file where task `1.2` is done
- **WHEN** a dry run executes the file
- **THEN** task `1.2` gets status `skipped`

### Requirement: Dry-run flag is mandatory
In Milestone 0 the `run` command SHALL require the `--dry-run` flag. Without it, the command SHALL exit with code 2 and a message stating that only dry runs are supported, without processing any task.

#### Scenario: Missing flag
- **WHEN** the user runs `factory run tasks.md`
- **THEN** the command exits with code 2
- **AND** the message states that only dry runs are supported

### Requirement: Run report and exit codes
A successful run SHALL print a human-readable report by default, or a JSON document with `--json`. The JSON SHALL hold, per task, `id`, `group`, `line`, `description`, `tier`, `tier_source`, `planned_model` (`null` for skipped tasks) and `status`, plus counts of simulated and skipped tasks. A successful run SHALL exit 0; a missing file, an invalid configuration or an invalid annotation SHALL exit 1.

#### Scenario: JSON report
- **WHEN** the user runs `factory run tasks.md --dry-run --json` on a valid file
- **THEN** standard output is a single JSON document with one entry per tracked task and the two counts
- **AND** the exit code is 0

#### Scenario: File without tracked tasks
- **WHEN** the user runs a dry run on a file with no tracked tasks
- **THEN** the report lists zero tasks and the exit code is 0

#### Scenario: Missing file
- **WHEN** the user runs a dry run on a path that does not exist
- **THEN** the command exits with code 1 and an error naming the path
