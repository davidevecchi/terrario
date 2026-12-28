# Repository map

This page shows which code depends on which, what a change can break, and which document owns each topic.
For the structure, the setup and the ports, refer to the [README](../README.md).

## Python

```mermaid
flowchart TB
    subgraph engine["engine/py/mapengine"]
        cache --> dem
        cache --> osm
        osm --> ways
        walk --> ways
        dem --> sar
        walk --> sar
        ways --> sar
        osm --> climbing
        sar --> serve
        climbing --> serve
        dem --> serve
    end
    subgraph sarfoot["sar-foot/sarfoot"]
        terrain --> prior
        prior --> problem
        prior --> agents
        agents --> population
        population --> clues
        prior --> clues
        problem --> poa
        problem --> video
        problem --> algos
        algos --> run
        prior --> poa
        agents --> poa
    end
    SAREnv["SAREnv/sarenv<br/>(datasets, Koester tables)"] --> terrain
    SAREnv --> prior
    walk --> prior
    walk --> problem
    walk --> agents
    ways --> terrain
    sar --> terrain
    osm --> spot["apps/spotlines/backend"]
    dem --> spot
```

An arrow goes from the code that is used to the code that uses it. In the code, `terrain` and `prior` import each other.

## Browser

`apps/spotlines` and `apps/sterrario` load `engine/js` through their `engine` symlink. A change in `engine/js` or
`engine/css` changes both apps and the engine page.

## What to test after a change

| Change in | Can break | Test |
|---|---|---|
| `mapengine/walk.py`, `ways.py`, `sar.py`, `data/walk_tables.json` | the planners, the prior, all walking overlays | `pytest engine/py/tests`, then `python -m tests.test_sarfoot` in `sar-foot/` |
| `mapengine/osm.py`, `dem.py`, `cache.py` | the engine server, spotlines, sar-foot | `pytest engine/py/tests`, then `pytest` in `apps/spotlines/` |
| `engine/js`, `engine/css` | the engine page and both apps | `node engine/tests/<name>.test.mjs`, then open the pages |
| `sar-foot/sarfoot` | the planners only | `python -m tests.test_sarfoot` in `sar-foot/` |
| `apps/spotlines/backend` | spotlines only | `pytest` in `apps/spotlines/` |

Run these suites one at a time: refer to "Memory" in [CLAUDE.md](../CLAUDE.md).

## Owner document of each topic

| Topic | Document | Main code |
|---|---|---|
| Engine: layout, Python package, routes | [engine/README.md](../engine/README.md) | `engine/` |
| Terrain layers and walk model | [Terrain and walk model](../wiki/Terrain-and-walk-model.md) | `mapengine/walk.py`, `ways.py`, `sarfoot/terrain.py` |
| Lost-person prior | [Lost-person prior](../wiki/Lost-person-prior.md) | `sarfoot/prior.py`, `poa.py`, `agents.py` |
| Search problem, sight range, metrics | [Search problem](../wiki/Search-problem.md) | `sarfoot/problem.py` |
| Planners | [Planners](../wiki/Planners.md) | `sarfoot/algos/` |
| Commands and options | [Commands](../wiki/Commands.md) | `sarfoot/`, `sar-foot/scripts/` |
| Results (final), and the older ones | [Results](../wiki/Results.md), [Results archive](../wiki/Results-archive.md) | `sar-foot/scripts/` |
| Course report | [report.tex](../sar-foot/report/report.tex) | `sar-foot/scripts/report.py`, `report_data.py`, `final.py` |
| The words | [Glossary](../wiki/Glossary.md) | |
| Italian cases | [Italian SAR cases](../wiki/Italian-SAR-cases.md) | `sar-foot/scripts/cases.py` |
| Field use | [Field operations](../wiki/Field-operations.md) | |
| Engine and sar-foot together | [Engine integration](../wiki/Engine-integration.md) | |
| sar-foot code layout and tests | [Development](../wiki/Development.md) | `sar-foot/` |
| Paper summaries | [sar-foot/docs/README.md](../sar-foot/docs/README.md) | |
| Spotlines | [CLAUDE.md](../apps/spotlines/CLAUDE.md), [README](../apps/spotlines/README.md) | `apps/spotlines/` |
| Spotlines anchor finder | [anchor-finding.md](../apps/spotlines/docs/anchor-finding.md) | `backend/anchors.py` |
| Sterrario | [README](../apps/sterrario/README.md) | `apps/sterrario/` |
| SAREnv: our local changes | [SAREnv/README.md](../SAREnv/README.md) | `SAREnv/` |
