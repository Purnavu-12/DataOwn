# Remotion Prior-Art Review

- **Repository:** [remotion-dev/remotion](https://github.com/remotion-dev/remotion)
- **Inspected revision:** [`a23faf756b3590df3b29873d214965d9dfc11b7f`](https://github.com/remotion-dev/remotion/commit/a23faf756b3590df3b29873d214965d9dfc11b7f)
- **Reported version during review:** 4.0.548
- **Review date:** 2026-12-03

## Why it matters

Remotion shows how a code-owned product can be used programmatically, edited in a local Studio, scaffolded from templates, and controlled by coding agents. DataOwn wants the same relationship between code, local visual tooling, automation, and agent access, applied to data analysis rather than video.

## Observed structure

Remotion separates major runtime and trust boundaries into packages:

- core runtime
- browser Player
- CLI
- project scaffolder
- Studio UI
- Studio server
- shared Studio contracts
- external Studio protocol
- feature packages
- templates
- documentation
- Agent Skills
- integration tests

The most useful separation is the Studio split: browser UI, privileged local server, and serializable contracts remain distinct.

Sources:

- [Repository package tree](https://github.com/remotion-dev/remotion/tree/main/packages)
- [Studio package](https://github.com/remotion-dev/remotion/tree/main/packages/studio)
- [Studio server](https://github.com/remotion-dev/remotion/tree/main/packages/studio-server)
- [Studio shared contracts](https://github.com/remotion-dev/remotion/tree/main/packages/studio-shared)

## Patterns to adopt

### Shared typed operation registry

Studio route names and request/response contracts have a canonical definition consumed by client and server. DataOwn should generate browser DTOs and API schemas from one versioned contract source.

### Thin interface layers

The CLI orchestrates package APIs instead of becoming the sole home of runtime behavior. DataOwn's CLI, FastAPI routes, MCP tools, and desktop shell must all call application services.

### Separate scaffolder

Remotion separates project creation from its ongoing CLI. DataOwn should eventually expose a small `create-dataown` path or `dataown init` package that uses a typed, centrally owned template registry.

### Canonical Agent Skills

Public product skills and contributor workflow skills have different audiences. Remotion keeps canonical skill sources and validates synchronized copies. DataOwn should keep one user-facing `skills/dataown/SKILL.md` plus separate contributor guidance in `AGENT.md` and future contributor skills.

### Exact package validation

Remotion packs release artifacts and checks the actual contents before publication. DataOwn should build, install, and inspect its wheel, source distribution, web bundle, and desktop assets before release.

### Cross-platform template tests

Generated templates are tested on Windows and Linux. This is essential for DataOwn because path containment and local process behavior are security-sensitive on Windows.

### Extension trust levels

Remotion does not treat every extension equally. DataOwn should distinguish pure Python plugins, typed configuration, chart plugins, document adapters, MCP tools, and any future code-installing extension by capability and approval level.

## Patterns to adapt

- Start with one Python package and one web workspace, not Remotion's package count.
- Use generated schema clients rather than duplicating TypeScript and Python DTOs.
- Pin template sources to release tags or digests instead of an unpinned branch.
- Keep editor operations read-only for sources in v1; DataOwn does not need Remotion-style source rewriting.
- Use CI-driven trusted publishing rather than developer-machine release scripts.

## Patterns to reject

- Package sprawl before boundaries require it
- Multiple independent option registries
- Unrestricted editor plugins
- Unpinned template downloads
- Direct release from a developer machine
- Mixed or implicit licensing
- Copying visual or implementation code from a custom-licensed repository

## Licensing constraint

Remotion's repository contains custom and mixed licensing. Its root license is not a standard permissive open-source license, and package-level licensing varies. DataOwn may learn from architecture and product behavior but must not copy Remotion code, templates, skill prose, or UI assets without exact file-level legal review.

Sources:

- [Remotion license](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md)
- [Remotion Agent Skills](https://www.remotion.dev/docs/agents/skills)
- [Remotion Studio Protocol security](https://www.remotion.dev/docs/studio-protocol/security)

## DataOwn implications

1. Keep `domain`, `application`, browser UI, local server, and transport contracts separate.
2. Make Studio a view and controller over the same pipeline used by CLI and MCP.
3. Keep template and skill registries canonical and test generated outputs.
4. Treat installation, source reveal, network access, and future downstream actions as separate capabilities.
5. Maintain an independent design language and implementation.
