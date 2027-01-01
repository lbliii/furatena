VENV_DIR ?= .venv
FREE_THREADED = env PYTHON_GIL=0
UV_RUN = $(FREE_THREADED) uv run
COVERAGE = $(FREE_THREADED) $(VENV_DIR)/bin/coverage
PYTHON = $(FREE_THREADED) $(VENV_DIR)/bin/python
PYTEST = $(UV_RUN) pytest -q --tb=short

.PHONY: help install test lint format format-check hygiene changelog-draft check-version release release-dry-run release-publish ty-audit ty-ratchet preflight preflight-static design-lint design-watch design-check graphify-baseline benchmark shard-residency-benchmark link-reconciliation-benchmark author-benchmark retrieval-benchmark serve stop build pages-build pdf-proof check clean \
	fast contract coverage browser browser-smoke browser-authoring browser-responsive agent \
	ci-fast ci-contract ci-coverage ci-export ci-layout ci-browser ci-browser-smoke \
	ci-browser-authoring ci-browser-responsive ci-browser-full ci-browser-htmx4-preview \
	ci-browser-chrome check-chrome-slots \
	ci-agent ci-pdf-proof ci-public-safety ci-release ci-scale

CORE_COVERAGE_SOURCE = furatena.catalog.graph,furatena.catalog.graph_schema,furatena.catalog.access,furatena.catalog.export,furatena.catalog.loader
CORE_COVERAGE_TESTS = \
	tests/test_access_isolation.py \
	tests/test_chirp_docs_graph_query.py \
	tests/test_chirp_docs_graph_structure.py \
	tests/test_chirp_docs_federation_and_semantic_search.py \
	tests/test_chirp_docs_rbac.py \
	tests/test_chirp_docs_catalog_surfaces.py \
	tests/test_chirp_docs_sources.py \
	tests/test_chirp_docs_static_export.py \
	tests/test_chirp_docs_reference_resolution.py \
	tests/test_chirp_docs_link_and_inventory_contracts.py \
	tests/test_remote_shards.py
BROWSER_TESTS = \
	tests/test_site_evals.py \
	tests/test_reader_visuals_browser.py \
	tests/test_cli_reference_browser.py \
	tests/test_python_reference_browser.py \
	tests/test_reader_review.py \
	tests/test_api_execution_browser.py \
	tests/test_api_sidebar_labels_browser.py \
	tests/test_author_sse_browser.py \
	tests/test_installed_reader_browser.py \
	tests/test_kida_shell_browser.py \
	tests/test_mcp_catalog_search_app_browser.py \
	tests/test_reader_parity.py \
	tests/test_chrome_stability.py
BROWSER_RESULTS ?= browser-results
PDF_PROOF_RESULTS ?= pdf-proof

help:
	@echo "Furatena"
	@echo "  make install      uv sync"
	@echo "  make serve        fura serve"
	@echo "  make stop         fura stop"
	@echo "  make build        fura build"
	@echo "  make pages-build  fura build for GitHub Pages"
	@echo "  make pdf-proof    build and verify browser/native PDF proof artifacts"
	@echo "  make check        fura check"
	@echo "  make test         pytest"
	@echo "  make lint         ruff check"
	@echo "  make ty-audit     report repo-wide ty diagnostics without blocking"
	@echo "  make ty-ratchet   enforce owned ty diagnostic budgets"
	@echo "  make format       apply Ruff 0.15.20 formatting"
	@echo "  make format-check verify Ruff 0.15.20 formatting"
	@echo "  make hygiene      changelog and actionable-error hygiene gates"
	@echo "  make changelog-draft  preview unreleased Towncrier notes"
	@echo "  make check-version    verify version alignment across pyproject, package, OpenAPI, uv.lock"
	@echo "  make release-dry-run VERSION=x.y.z  preview release PR steps without writing"
	@echo "  make release VERSION=x.y.z          bump version, assemble changelog, open release PR"
	@echo "  make release-publish                tag merged main commit and create GitHub Release"
	@echo "  make benchmark    index/freeze/query/search timing report"
	@echo "  make shard-residency-benchmark  tiered 100-mount residency profile"
	@echo "  make link-reconciliation-benchmark  incremental 400-shard link profile"
	@echo "  make author-benchmark  author startup/request/validation timing report"
	@echo "  make retrieval-benchmark  known-answer ranking quality/cost report"
	@echo ""
	@echo "CI lanes (see docs/CI.md)"
	@echo "  make design-lint  check Studio action labels and sizing tokens"
	@echo "  make design-watch recheck Studio design on file saves"
	@echo "  make design-check run design-lint and one Chromium autosave and layout test"
	@echo "  make preflight    design-check, format, ruff, ty ratchet, import gates and layer contracts"
	@echo "  make preflight-static  non-browser checks for dependency automation"
	@echo "  make ci-fast      lint + ty ratchets + core unit tests (~30s)"
	@echo "  make ci-contract  hypermedia/content contract tests (~60s)"
	@echo "  make ci-coverage  core per-module coverage ratchets (~60s)"
	@echo "  make ci-export    export tests + Pages build and layout checks"
	@echo "  make ci-layout    check rendered layouts in an existing Pages build"
	@echo "  make ci-browser   Playwright author browser tests (~60s)"
	@echo "  make ci-browser-smoke       critical search/navigation/reload browser paths"
	@echo "  make ci-browser-authoring   author preview, save, and create browser paths"
	@echo "  make ci-browser-responsive  responsive viewport browser paths"
	@echo "  make ci-browser-full        complete browser regression tier"
	@echo "  make ci-browser-chrome      chrome stability, rail density, and slot checks"
	@echo "  make check-chrome-slots     verify shell nav templates declare chrome slots"
	@echo "  make ci-agent     agent/MCP lint and tests (~30s)"
	@echo "  make ci-pdf-proof cross-head PDF generation, structure, and raster proof"
	@echo "  make ci-release   isolated wheel + sdist install smoke (~3m)"
	@echo "  make ci-scale SCALE_SITE=datadog|kubernetes  compare the wheel with a pinned reference"

install:
	$(FREE_THREADED) uv sync --group dev

serve:
	$(UV_RUN) fura serve

stop:
	$(UV_RUN) fura stop

build:
	$(UV_RUN) fura build

pages-build:
	$(FREE_THREADED) ./scripts/pages-build.sh

pdf-proof: ci-pdf-proof

check:
	$(UV_RUN) fura check

test:
	$(PYTEST)

lint:
	$(UV_RUN) ruff check src tests app

format:
	$(UV_RUN) ruff format .

format-check:
	$(UV_RUN) ruff format --check .

hygiene:
	$(UV_RUN) python scripts/check_changelog_fragments.py
	$(UV_RUN) python scripts/lint_raise_messages.py

changelog-draft:
	$(UV_RUN) towncrier build --draft --version "$${VERSION:-NEXT}"

check-version:
	$(UV_RUN) python scripts/release.py check

release-dry-run:
	@if [ -z "$(VERSION)" ]; then echo "Usage: make release-dry-run VERSION=x.y.z"; exit 1; fi
	$(UV_RUN) python scripts/release.py prepare --version "$(VERSION)" --dry-run

release:
	@if [ -z "$(VERSION)" ]; then echo "Usage: make release VERSION=x.y.z (for package smoke run make ci-release)"; exit 1; fi
	$(UV_RUN) python scripts/release.py prepare --version "$(VERSION)"

release-publish:
	$(UV_RUN) python scripts/release.py publish

import-contracts:
	$(UV_RUN) lint-imports --no-cache

ty-audit:
	$(UV_RUN) python scripts/check_ty_diagnostics.py --report-only --json

ty-ratchet:
	$(UV_RUN) python scripts/check_ty_diagnostics.py

design-lint:
	$(UV_RUN) python scripts/check_studio_design.py

design-watch:
	$(UV_RUN) python scripts/check_studio_design.py --watch

design-check: design-lint
	FURA_REQUIRE_CHROMIUM=1 $(PYTEST) tests/test_author_sse_browser.py::test_studio_design_preflight

preflight: format-check design-check preflight-static

preflight-static: format-check design-lint import-contracts
	$(UV_RUN) ruff check src tests app scripts/check_dependency_imports.py scripts/check_internal_imports.py scripts/import_contracts.py scripts/check_studio_design.py
	$(MAKE) ty-ratchet
	$(UV_RUN) python scripts/check_dependency_imports.py
	$(UV_RUN) python scripts/check_internal_imports.py

graphify-baseline:
	env -u PYTHON_GIL uv run python scripts/graphify_baseline.py --package src/furatena --graphify --out docs/audit/graphify-baseline.md
	grep -q "graphify 0.9.112 nodes / edges" docs/audit/graphify-baseline.md
	printf '\n' >> docs/audit/graphify-baseline.md
	cat docs/audit/graphify-baseline-notes.md >> docs/audit/graphify-baseline.md

benchmark:
	$(UV_RUN) python scripts/benchmark_catalog.py $(BENCHMARK_ARGS)

shard-residency-benchmark:
	$(UV_RUN) python scripts/benchmark_shard_residency.py $(BENCHMARK_ARGS)

link-reconciliation-benchmark:
	$(UV_RUN) python scripts/benchmark_link_reconciliation.py $(BENCHMARK_ARGS)

author-benchmark:
	$(UV_RUN) python scripts/benchmark_author_runtime.py $(BENCHMARK_ARGS)

retrieval-benchmark:
	$(UV_RUN) python scripts/benchmark_retrieval.py $(BENCHMARK_ARGS)

fast: ci-fast

contract: ci-contract

coverage: ci-coverage

browser: ci-browser

browser-smoke: ci-browser-smoke

browser-authoring: ci-browser-authoring

browser-responsive: ci-browser-responsive

agent: ci-agent


# The runtime compiler and the CLI used to audit authored styles evolve independently.
.PHONY: style-check
style-check:
	env -u PYTHON_GIL uv run --no-project --python 3.14 --with 'plume-pages==0.5.1' plume design --review --check

.PHONY: plume-check
plume-check:
	sh app/site_templates/render.sh --check
	$(PYTHON) app/site_templates/verify.py

check-chrome-slots:
	$(UV_RUN) python scripts/check_chrome_slots.py

ci-fast: format-check design-lint hygiene plume-check import-contracts check-chrome-slots
	$(UV_RUN) python scripts/release.py check
	$(UV_RUN) ruff check src tests app
	$(MAKE) ty-ratchet
	$(UV_RUN) ty check \
		src/furatena/catalog/author_truth.py \
		src/furatena/catalog/record_types.py \
		src/furatena/catalog/export.py \
		src/furatena/catalog/graph_schema.py \
		src/furatena/catalog/query.py \
		src/furatena/catalog/retrieval_dataset.py \
		src/furatena/catalog/retrieval_metrics.py \
		src/furatena/catalog/audit_store.py \
		src/furatena/catalog/rate_limit.py \
		src/furatena/catalog/safe_html.py \
		src/furatena/catalog/operational_status.py \
		src/furatena/catalog/observability.py \
		src/furatena/catalog/source_sync_state.py \
		src/furatena/catalog/operation_lease.py \
		src/furatena/catalog/atomic_directory.py \
		src/furatena/catalog/edition_shards.py \
		src/furatena/catalog/federation_publish.py \
		src/furatena/catalog/federation_s3.py \
		src/furatena/catalog/publication_provider.py \
		src/furatena/catalog/capability_policy.py \
		src/furatena/catalog/publication_approvals.py \
		src/furatena/catalog/publication_contracts.py \
		src/furatena/catalog/publication_state.py \
		src/furatena/catalog/publication_workflow_store.py \
		src/furatena/catalog/publication_workflow.py \
		src/furatena/catalog/publication_conformance.py \
		src/furatena/catalog/public_projection.py \
		src/furatena/catalog/preview_contracts.py \
		src/furatena/catalog/preview_security.py \
		src/furatena/catalog/railway_preview.py \
		src/furatena/catalog/railway_preview_controller.py \
		src/furatena/catalog/preview_conformance.py \
		src/furatena/catalog/author_benchmarks.py \
		src/furatena/catalog/pdf_proof.py \
		src/furatena/catalog/mcp.py \
		src/furatena/catalog/loader.py \
		src/furatena/catalog/remote_shards.py \
		src/furatena/catalog/registry.py \
		src/furatena/catalog/link_reconciliation.py \
		src/furatena/catalog/link_reconciliation_benchmarks.py \
		src/furatena/catalog/shard_discovery.py \
		src/furatena/catalog/shard_residency_benchmarks.py \
		src/furatena/catalog/sources/git.py \
		src/furatena/catalog/sources/types.py \
		src/furatena/catalog/author_store.py \
		src/furatena/catalog/authoring.py \
		src/furatena/catalog/lifecycle.py \
		src/furatena/catalog/models.py \
		src/furatena/cli/commands/publish_shard.py \
		src/furatena/cli/contracts.py \
		src/furatena/catalog/validation.py
	$(PYTEST) \
		tests/test_catalog_nav.py \
		tests/test_docs_journeys.py \
		tests/test_access_isolation.py \
		tests/test_reader_export.py \
		tests/test_reader_auth.py \
		tests/test_managed_reader.py \
		tests/test_reader_retention.py \
		tests/test_support_policy.py \
		tests/test_agent_verify_plugin.py \
		tests/test_release_publishing.py \
		tests/test_check_distributions.py \
		tests/test_live_slo.py \
		tests/test_hygiene_baseline.py \
		tests/test_activation_measurement.py \
		tests/test_adoption_scorecard.py \
		tests/test_afdocs_score_lane.py \
		tests/test_stack_scores.py \
		tests/test_audit_store.py \
		tests/test_rate_limit.py \
		tests/test_operational_status.py \
		tests/test_observability.py \
		tests/test_source_sync_state.py \
		tests/test_git_edition_discovery.py \
		tests/test_edition_shards.py \
		tests/test_federation_artifacts.py \
		tests/test_federation_publish.py \
		tests/test_federation_s3.py \
		tests/test_cli_publish_shard.py \
		tests/test_operation_coordination.py \
		tests/test_publication_provider_contracts.py \
		tests/test_publication_provider_schemas.py \
		tests/test_studio_design.py \
		tests/test_ci_lanes.py \
		tests/test_scale_qualification.py \
		tests/test_ci_orphan_runs.py \
		tests/test_ci_cost_ratchets.py \
		tests/test_ci_event_gates.py \
		tests/test_ci_preview_scope.py \
		tests/test_ci_preview_fast.py \
		tests/test_ci_path_classifier.py \
		tests/test_pmd_export.py \
		tests/test_ci_workflow_policy.py \
		tests/test_capability_policy.py \
		tests/test_capability_schemas.py \
		tests/test_publication_approvals.py \
		tests/test_publication_approval_schemas.py \
		tests/test_publication_contracts.py \
		tests/test_publication_state.py \
		tests/test_publication_workflow_store.py \
		tests/test_publication_workflow_service.py \
		tests/test_publication_adversarial_conformance.py \
		tests/test_public_projection_schemas.py \
		tests/test_publication_workflow_schemas.py \
		tests/test_publication_schemas.py \
		tests/test_publication_fixtures.py \
		tests/test_preview_contracts.py \
		tests/test_preview_schemas.py \
		tests/test_preview_fixtures.py \
		tests/test_preview_security.py \
		tests/test_railway_preview.py \
		tests/test_railway_preview_controller.py \
		tests/test_preview_conformance.py \
		tests/test_preview_reporting_workflow.py \
		tests/test_pdf_proof.py \
		tests/test_starter_repositories.py \
		tests/test_site_upgrade.py \
		tests/test_migration_playbooks.py \
		tests/test_benchmark_harness.py \
		tests/test_catalog_update_boundaries.py \
		tests/test_shard_link_reconciliation.py \
		tests/test_shard_residency_benchmark.py \
		tests/test_remote_shards.py \
		tests/test_author_benchmark_harness.py \
		tests/test_author_preview_watch.py \
		tests/test_validation_snapshots.py \
		tests/test_chirp_docs_incremental.py \
		tests/test_freeze_incremental.py \
		tests/test_docs_core.py \
		tests/test_domain_errors.py \
		tests/test_embedding_providers.py \
		tests/test_gateway_identity.py \
		tests/test_catalog_imports.py \
		tests/test_record_types.py \
		tests/test_enterprise_pilots.py \
		tests/test_retrieval_dataset.py \
		tests/test_retrieval_benchmarks.py \
		tests/test_retrieval_conformance.py \
		tests/test_retrieval_feedback.py \
		tests/test_retrieval_metrics.py \
		tests/test_site_trials.py \
		tests/test_search_hot_paths.py \
		tests/test_search_parity.py \
		tests/test_typed_search_freeze_options.py \
		tests/test_safe_html_boundaries.py \
		tests/test_homepage_layouts.py \
		tests/test_site_config.py \
		tests/test_theme_lint.py \
		tests/test_theme_pack.py \
		tests/test_theme_preset.py \
		tests/test_reader_contract.py \
		tests/test_reader_rollout.py \
		tests/test_reader_upgrade.py \
		tests/test_ty_diagnostic_ratchet.py \
		tests/stewards

ci-contract:
	$(PYTEST) -m "not browser" tests/test_site_evals.py
	$(PYTHON) scripts/generate_furatena_openapi.py --check
	$(PYTHON) scripts/generate_furatena_references.py --check
	$(PYTEST) tests/test_furatena_openapi.py tests/test_furatena_references.py
	$(PYTEST) tests/test_playground*.py tests/test_example_runtime.py
	$(PYTEST) -m "not browser" tests/test_reader_parity.py
	$(UV_RUN) fura check
	$(UV_RUN) fura docs-reference \
		--output content/furatena/docs/reference/generated-cli-config.md --check
	$(UV_RUN) fura docs-quality
	$(PYTEST) tests/test_fura_cli_standalone.py -k "api_diff or openapi"
	$(PYTEST) \
		tests/test_site_settings.py \
		tests/test_brand_colors.py \
		tests/test_editorial_text.py \
		tests/test_author_store.py \
		tests/test_author_review.py \
		tests/test_author_github.py \
		tests/test_studio_delivery.py \
		tests/test_studio_preview.py \
		tests/test_team_store.py \
		tests/test_signin.py \
		tests/test_author_authorization.py \
		tests/test_author_truth.py \
		tests/test_edition_projection.py \
		tests/test_public_projection.py \
		tests/test_docs_contracts.py \
		tests/test_docs_quality.py \
		tests/test_integrator_operations_reference.py \
		tests/test_chirp_docs_content_lint.py \
		tests/test_chirp_docs_response_conformance.py \
		tests/test_route_manifest.py \
		tests/test_kida_component_seams.py \
		tests/test_builtin_layouts.py \
		tests/test_chirp_contract_inventory.py \
		tests/test_native_compact.py \
		tests/test_callout_search.py \
		tests/test_chirp_docs_template_stack.py \
		tests/test_chirp_docs_view_lint.py \
		tests/test_csp.py \
		tests/test_shell_boost_links.py

ci-coverage:
	$(COVERAGE) erase
	FURA_TEST_FROZEN_DIR="$$(mktemp -d)/frozen" \
		$(COVERAGE) run --branch --source=$(CORE_COVERAGE_SOURCE) -m pytest -q $(CORE_COVERAGE_TESTS)
	$(COVERAGE) json -o .coverage-core.json
	$(PYTHON) scripts/check_core_coverage.py .coverage-core.json
	$(COVERAGE) report -m

PAGES_PLAYGROUND_URL := https://furatena-reference-gateway-production.up.railway.app/_api/try-it

ci-export:
	env -u FURA_BASE_URL -u FURA_BASE_PATH -u FURA_WORKERS $(PYTEST) \
		tests/test_chirp_docs_static_export.py \
		tests/test_static_export_optimizations.py \
		tests/test_release_feed.py \
		tests/test_subpath_portability.py \
		tests/test_toc_heading_ids.py \
		tests/test_catalog_navigation.py \
		tests/test_portable_autodoc.py \
		tests/test_reproducible_catalog.py \
		tests/test_static_social_cards.py \
		tests/test_static_artifact_audit.py \
		tests/test_chirp_docs_workers.py
	FURA_BASE_URL=https://lbliii.github.io/furatena \
		FURA_BASE_PATH=/furatena \
		FURA_WORKERS=8 \
		FURA_PLAYGROUND_URL=$(PAGES_PLAYGROUND_URL) \
		$(MAKE) pages-build
	grep -Fq 'data-playground-url="$(PAGES_PLAYGROUND_URL)"' app/public/http/furatena/searchdocuments/index.html || \
		{ echo "Pages export missing the search playground. Check FURA_PLAYGROUND_URL and rebuild." >&2; exit 1; }
	$(MAKE) ci-layout
	bash scripts/audit-showcase.sh $(UV_RUN) python -m furatena.catalog.artifact_audit app/public

ci-layout:
	$(UV_RUN) python scripts/ci_layout.py

ci-browser:
	$(MAKE) ci-browser-full

ci-browser-smoke:
	mkdir -p $(BROWSER_RESULTS)
	$(PYTEST) --junitxml=$(BROWSER_RESULTS)/smoke.xml \
		-m "browser and browser_smoke" $(BROWSER_TESTS)

ci-browser-authoring:
	mkdir -p $(BROWSER_RESULTS)
	$(PYTEST) --junitxml=$(BROWSER_RESULTS)/authoring.xml \
		-m "browser and browser_authoring" $(BROWSER_TESTS)

ci-browser-responsive:
	mkdir -p $(BROWSER_RESULTS)
	$(PYTEST) --junitxml=$(BROWSER_RESULTS)/responsive.xml \
		-m "browser and browser_responsive" $(BROWSER_TESTS)

ci-browser-full:
	mkdir -p $(BROWSER_RESULTS)
	$(PYTEST) --junitxml=$(BROWSER_RESULTS)/full.xml \
		-m "browser and browser_full" $(BROWSER_TESTS)

ci-browser-htmx4-preview:
	mkdir -p $(BROWSER_RESULTS)
	$(PYTEST) \
		--junitxml=$(BROWSER_RESULTS)/htmx4-preview.xml \
		-m "browser and browser_htmx4" $(BROWSER_TESTS)

ci-browser-chrome:
	mkdir -p $(BROWSER_RESULTS)
	$(PYTEST) --junitxml=$(BROWSER_RESULTS)/chrome.xml \
		-m "browser and browser_chrome" $(BROWSER_TESTS)

ci-agent:
	$(UV_RUN) fura check --agent-only --json
	$(PYTEST) tests/test_fura_cli_standalone.py -k "agent or mcp or evals"

ci-public-safety:
	$(PYTEST) \
		tests/test_public_safety_proof_map.py \
		tests/test_visibility_audit.py \
		tests/test_public_projection.py \
		tests/test_access_isolation.py \
		tests/test_chirp_docs_rbac.py \
		tests/test_retrieval_conformance.py \
		tests/test_preview_security.py
	$(PYTEST) \
		tests/test_fura_cli_standalone.py::test_export_excludes_unlinked_draft_pages \
		tests/test_fura_cli_standalone.py::test_export_json_reports_public_visibility_leak \
		tests/test_fura_cli_standalone.py::test_freeze_excludes_draft_pages_from_frozen_ir_and_preview \
		tests/test_fura_cli_standalone.py::test_author_mode_indexes_drafts_with_public_output_filtering

ci-pdf-proof:
	mkdir -p $(PDF_PROOF_RESULTS)
	FURA_BASE_URL=http://127.0.0.1 FURA_BASE_PATH=/ \
		FURA_OUTPUT_ROOT="$(PWD)/$(PDF_PROOF_RESULTS)" \
		./scripts/pages-build.sh "$(PWD)/$(PDF_PROOF_RESULTS)/site"
	FURA_FROZEN_DIR="$(PWD)/$(PDF_PROOF_RESULTS)/frozen" \
		$(UV_RUN) python scripts/pdf_proof.py \
		--app-root app \
		--browser-matrix --site-root "$(PDF_PROOF_RESULTS)/site" \
		--output "$(PDF_PROOF_RESULTS)/artifacts" \
		--baseline config/pdf-proof-baseline.json

.PHONY: ci-migrated-readers
ci-migrated-readers:
	@set -eu; \
	if [ -z "$${FURA_READER_MANIFEST:-}" ] && [ -z "$${FURA_LIBRARY_REPOS:-}" ]; then \
		export FURA_READER_MANIFEST=build/reader-baselines.json; \
		$(UV_RUN) python scripts/reader_baselines.py --write "$$FURA_READER_MANIFEST"; \
	fi; \
	$(UV_RUN) python -m pytest -v -rs --tb=short scripts/migrated_readers.py

.PHONY: ci-library-visuals
ci-library-visuals:
	@set -eu; \
	mkdir -p browser-results/libraries; \
	reports="$$(mktemp -d browser-results/libraries/run.XXXXXXXX)"; \
	echo "Library captures: $$reports"; \
	FURA_READER_MANIFEST=config/reader-baselines.json FURA_READER_SNAPSHOT=current \
	FURA_READER_BROWSERS=chromium FURA_READER_SHARD=1/1 FURA_READER_REPORT_DIR="$$reports" \
		$(MAKE) ci-migrated-readers; \
	$(UV_RUN) python -m tests.reader_visuals "$$reports"

ci-scale:
	$(UV_RUN) python scripts/benchmark_scale.py --site "$(SCALE_SITE)" --fetch-pinned \
		--baseline build/scale-reference/src --dist dist \
		--report "build/scale-results/$(SCALE_SITE).json"

ci-release:
	$(UV_RUN) python scripts/release.py check
	# Keep the qualification bundle restricted to the testable distributions.
	$(FREE_THREADED) uv build --clear --no-sources --no-create-gitignore
	$(PYTHON) scripts/check_distributions.py --dist-dir dist

clean:
	rm -rf app/frozen app/public app/.docs-cache app/.docs-cache-test .pytest_cache .ruff_cache dist build *.egg-info

.PHONY: verify-visual
BASE ?= origin/main
HEAD ?= HEAD
VERIFY_OUT ?= .verify-artifacts/visual-diff/latest
verify-visual:
	$(UV_RUN) python scripts/verify/visual_diff.py --base $(BASE) --head $(HEAD) --output $(VERIFY_OUT)
