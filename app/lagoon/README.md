# Lagoon toolbar and homepage example

Edit `toolbar.plume` or `example.plume` and run `sh app/lagoon/render.sh` from the repository root.
Use `sh app/lagoon/render.sh --check` to verify both sets of partials.
Use an isolated free-threaded Python 3.14 authoring environment with
`PYTHON_GIL=0`, Plume 0.1.0rc1 (f395030f92df077f4a2a60babf8602fb566ed544)
and Kida af0cbf82f1cbb406793e1e88ba1ed7b9c2c35d78.

The checked-in render keeps the server and static exporter on the same
runtime dependencies. The catalog uses the full toolbar. The landing pages
reuse the appearance block alongside their existing navigation. Search,
appearance persistence, routes and document data stay with Furatena.
