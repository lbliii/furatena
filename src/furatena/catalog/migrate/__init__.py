"""Content migration helpers — MDX to canonical Patitas markdown."""

from furatena.catalog.migrate.hugo import (
    HugoImportResult,
    HugoLanguage,
    HugoSiteConfig,
    LocaleImportMetrics,
    build_hugo_dry_run_report,
    import_hugo_site,
    parse_hugo_frontmatter,
    parse_hugo_site_config,
    render_hugo_dry_run_markdown,
    run_hugo_build,
    transform_hugo_shortcodes,
    write_hugo_dry_run_report,
)
from furatena.catalog.migrate.mdx import (
    MigrateReport,
    migrate_mdx_file,
    migrate_mdx_paths,
    migrate_mounts,
)
from furatena.catalog.migrate.remediation import (
    SafeRemediationResult,
    remediate_mdx_file_safely,
    remediate_mdx_paths_safely,
    remediation_plan,
)
from furatena.catalog.migrate.report import (
    build_migration_report,
    render_migration_report,
)

__all__ = [
    "HugoImportResult",
    "HugoLanguage",
    "HugoSiteConfig",
    "LocaleImportMetrics",
    "MigrateReport",
    "SafeRemediationResult",
    "build_hugo_dry_run_report",
    "build_migration_report",
    "import_hugo_site",
    "migrate_mdx_file",
    "migrate_mdx_paths",
    "migrate_mounts",
    "parse_hugo_frontmatter",
    "parse_hugo_site_config",
    "remediate_mdx_file_safely",
    "remediate_mdx_paths_safely",
    "remediation_plan",
    "render_hugo_dry_run_markdown",
    "render_migration_report",
    "run_hugo_build",
    "transform_hugo_shortcodes",
    "write_hugo_dry_run_report",
]
