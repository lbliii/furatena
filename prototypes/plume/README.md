# Furatena on Plume: parked design prototype

This is a clickable design prototype of Furatena at its mature end state, built as a
Plume route tree and rendered by Kida. It is **not production code**. Its purpose is to
let an agent or a person study what Furatena's surfaces and states look like. The
content is made up (a fictional company, "Halyard").

**Parked.** This lives only on the prototype branches and changes nothing on Furatena's
main. It needs no Kida upgrade and is not part of any Furatena release.

It uses Plume's shared data folder, so it needs a Plume checkout on the
`plume/shared-data-folder` branch.

## Layout

- `app/`: the Plume route tree. `_data/` holds the shared data that pages read with `shared = "name"`.
- `gen/`: the generator. `content.py` is the fake content, `pages*.py` are the surfaces, and `theme.css` is the docs variant of the chirp-ui Opal theme. Running the generator rewrites `app/`, including `_data/`.

## Run it

```bash
git clone -b plume/shared-data-folder https://github.com/lbliii/plume.git /tmp/plume-shared
cd /tmp/plume-shared && python3.14 -m venv .venv && .venv/bin/pip install -e . bengal-chirp itsdangerous

cd <furatena checkout>/prototypes/plume
/tmp/plume-shared/.venv/bin/plume check app
/tmp/plume-shared/.venv/bin/plume serve app --port 8931
```

- Port: **8931** (8765 is the Plume store sample).
- Start at the prototype map: http://localhost:8931/map
- Reading view: http://localhost:8931/spaces/halyard/read/deploy

To rebuild the app from the generator:

```bash
cd gen && /tmp/plume-shared/.venv/bin/python gen.py
```

## What is faked

Real-time collaboration, saving, accept/reject, invite, restore and rollback buttons,
search as you type, and the try-it console are mock-ups. Each state is its own route.
See the surface notes in the prototype review.
