from dataclasses import dataclass
from typing import Iterable, Literal


OrganizationType = Literal[
    "HOUSING",
    "TEMPLE",
    "BUSINESS",
    "PROFESSIONAL",
    "LEGAL",
]

VALID_ORGANIZATION_TYPES: set[str] = {
    "HOUSING",
    "TEMPLE",
    "BUSINESS",
    "PROFESSIONAL",
    "LEGAL",
}

APP_KEY_TO_ORG_TYPE: dict[str, str] = {
    "gruhamitra": "HOUSING",
    "mandirmitra": "TEMPLE",
    "mitrabooks": "BUSINESS",
    "legalmitra": "LEGAL",
    "officemitra": "BUSINESS",
    "mitracfo": "BUSINESS",
}

DEFAULT_MODULES_BY_ORG_TYPE: dict[str, tuple[str, ...]] = {
    "HOUSING": ("housing", "accounting", "audit"),
    "TEMPLE": ("temple", "accounting", "audit"),
    "BUSINESS": ("business", "accounting", "gst", "inventory", "audit"),
    "PROFESSIONAL": ("professional", "accounting", "billing", "audit"),
    "LEGAL": ("legal", "rag", "compliance", "audit"),
}

MODULE_API_PREFIXES: dict[str, str] = {
    "accounting": "/api/v1/accounting",
    "audit": "/api/v1/audit",
    "housing": "/api/v1/housing",
    "temple": "/api/v1/temple",
    "business": "/api/v1/business",
    "professional": "/api/v1/professional",
    "gst": "/api/v1/accounting",
    "inventory": "/api/v1/inventory",
    "billing": "/api/v1/billing",
    "legal": "/api/v1/legal",
    "rag": "/api/v1/rag",
    "compliance": "/api/v1/legal",
    "legal_ai": "/api/v1/legal/ai",
    "office_ai": "/api/v1/officemitra",
    "mitra_cfo": "/api/v1/cfo",
}

MODULE_FRONTEND_PATHS: dict[str, str] = {
    "accounting": "/accounting",
    "audit": "/audit",
    "housing": "/housing",
    "temple": "/temple",
    "business": "/business",
    "professional": "/professional",
    "gst": "/gst",
    "inventory": "/inventory",
    "billing": "/billing",
    "legal": "/legal",
    "rag": "/legal/research",
    "compliance": "/legal/compliance",
    "legal_ai": "/legal/assistant",
    "office_ai": "/business/office-ai",
    "mitra_cfo": "/cfo",
}

MODULE_NAV_GROUPS: dict[str, str] = {
    "accounting": "Finance",
    "audit": "Administration",
    "housing": "Operations",
    "temple": "Operations",
    "business": "Operations",
    "professional": "Operations",
    "gst": "Compliance",
    "inventory": "Operations",
    "billing": "Finance",
    "legal": "Legal",
    "rag": "Legal",
    "compliance": "Compliance",
    "legal_ai": "AI Assistant",
    "office_ai": "AI Assistant",
    "mitra_cfo": "Finance",
}

NAV_GROUP_ORDER: tuple[str, ...] = (
    "Operations",
    "Finance",
    "Compliance",
    "Legal",
    "Research",
    "AI Assistant",
    "Administration",
)


@dataclass(frozen=True)
class ModuleDefinition:
    module_key: str
    display_name: str
    allowed_organization_types: frozenset[str]
    allowed_app_keys: frozenset[str]
    minimum_plan: str = "free"
    default_enabled: bool = True
    features: tuple[str, ...] = ()


MODULE_REGISTRY: dict[str, ModuleDefinition] = {
    "accounting": ModuleDefinition(
        module_key="accounting",
        display_name="MitraBooks Accounting Engine",
        allowed_organization_types=frozenset({"HOUSING", "TEMPLE", "BUSINESS", "PROFESSIONAL"}),
        allowed_app_keys=frozenset({"gruhamitra", "mandirmitra", "mitrabooks"}),
        features=("coa", "journal", "ledger", "reports"),
    ),
    "audit": ModuleDefinition(
        module_key="audit",
        display_name="Audit Log",
        allowed_organization_types=frozenset(VALID_ORGANIZATION_TYPES),
        allowed_app_keys=frozenset({"gruhamitra", "mandirmitra", "mitrabooks", "legalmitra"}),
        features=("audit_log",),
    ),
    "housing": ModuleDefinition(
        module_key="housing",
        display_name="GruhaMitra Housing Operations",
        allowed_organization_types=frozenset({"HOUSING"}),
        allowed_app_keys=frozenset({"gruhamitra", "mitrabooks"}),
        features=("flats", "residents", "maintenance", "complaints"),
    ),
    "temple": ModuleDefinition(
        module_key="temple",
        display_name="MandirMitra Temple Operations",
        allowed_organization_types=frozenset({"TEMPLE"}),
        allowed_app_keys=frozenset({"mandirmitra", "mitrabooks"}),
        features=("donations", "sevas", "hundi", "festivals"),
    ),
    "business": ModuleDefinition(
        module_key="business",
        display_name="MitraBooks Business Operations",
        allowed_organization_types=frozenset({"BUSINESS"}),
        allowed_app_keys=frozenset({"mitrabooks"}),
        features=("customers", "vendors", "invoices"),
    ),
    "professional": ModuleDefinition(
        module_key="professional",
        display_name="MitraBooks Professional Services",
        allowed_organization_types=frozenset({"PROFESSIONAL"}),
        allowed_app_keys=frozenset({"mitrabooks"}),
        features=("clients", "billing", "appointments"),
    ),
    "gst": ModuleDefinition(
        module_key="gst",
        display_name="GST Compliance",
        allowed_organization_types=frozenset({"BUSINESS"}),
        allowed_app_keys=frozenset({"mitrabooks"}),
        minimum_plan="pro",
        features=("gst_returns", "gst_reports"),
    ),
    "inventory": ModuleDefinition(
        module_key="inventory",
        display_name="Inventory",
        allowed_organization_types=frozenset({"BUSINESS"}),
        allowed_app_keys=frozenset({"mitrabooks"}),
        minimum_plan="pro",
        features=("stock_items", "stock_movements"),
    ),
    "billing": ModuleDefinition(
        module_key="billing",
        display_name="Billing",
        allowed_organization_types=frozenset({"PROFESSIONAL"}),
        allowed_app_keys=frozenset({"mitrabooks"}),
        features=("professional_billing",),
    ),
    "legal": ModuleDefinition(
        module_key="legal",
        display_name="LegalMitra Legal Workflow",
        allowed_organization_types=frozenset({"LEGAL"}),
        allowed_app_keys=frozenset({"legalmitra"}),
        features=("cases", "documents", "workflow"),
    ),
    "rag": ModuleDefinition(
        module_key="rag",
        display_name="Legal Research RAG",
        allowed_organization_types=frozenset({"LEGAL"}),
        allowed_app_keys=frozenset({"legalmitra"}),
        minimum_plan="pro",
        features=("legal_research", "citations"),
    ),
    "compliance": ModuleDefinition(
        module_key="compliance",
        display_name="Compliance Calendar",
        allowed_organization_types=frozenset({"LEGAL"}),
        allowed_app_keys=frozenset({"legalmitra"}),
        features=("deadlines", "reminders"),
    ),
    "legal_ai": ModuleDefinition(
        module_key="legal_ai",
        display_name="Legal AI Assistant",
        allowed_organization_types=frozenset({"LEGAL"}),
        allowed_app_keys=frozenset({"legalmitra"}),
        minimum_plan="elite",
        default_enabled=False,
        features=("claude_for_legal",),
    ),
    "office_ai": ModuleDefinition(
        module_key="office_ai",
        display_name="OfficeMitra AI",
        allowed_organization_types=frozenset({"BUSINESS", "PROFESSIONAL", "HOUSING", "TEMPLE", "LEGAL"}),
        allowed_app_keys=frozenset(
            {"officemitra", "mitrabooks", "legalmitra", "gruhamitra", "mandirmitra"}
        ),
        minimum_plan="pro",
        default_enabled=False,
        features=(
            "tasks",
            "email",
            "brief",
            "calendar",
            "meeting_notes",
            "notifications",
            "writeback",
            "workflows",
            "mis",
            "review",
            "documents",
            "agents",
        ),
    ),
    "mitra_cfo": ModuleDefinition(
        module_key="mitra_cfo",
        display_name="MitraCFO Virtual CFO",
        allowed_organization_types=frozenset({"BUSINESS", "PROFESSIONAL", "HOUSING", "TEMPLE"}),
        allowed_app_keys=frozenset({"mitracfo", "mitrabooks", "gruhamitra", "mandirmitra"}),
        minimum_plan="starter",
        default_enabled=False,
        features=("diagnostics", "brief", "board_pack", "simulate", "analytics"),
    ),
}


class ModuleAccessError(ValueError):
    pass


def normalize_organization_type(value: str | None, *, app_key: str | None = None) -> str:
    raw = str(value or "").strip().upper()
    aliases = {
        "GRUHAMITRA": "HOUSING",
        "GHARMITRA": "HOUSING",
        "MANDIRMITRA": "TEMPLE",
        "MITRABOOKS": "BUSINESS",
        "LEGALMITRA": "LEGAL",
        "OFFICEMITRA": "BUSINESS",
        "SOCIETY": "HOUSING",
        "TEMPLE_TRUST": "TEMPLE",
    }
    normalized = aliases.get(raw, raw)
    if normalized in VALID_ORGANIZATION_TYPES:
        return normalized

    app_based = APP_KEY_TO_ORG_TYPE.get(str(app_key or "").strip().lower())
    if app_based:
        return app_based

    if raw:
        return normalized

    return "BUSINESS"


def _normalize_modules(values: Iterable[str] | None) -> list[str]:
    seen: set[str] = set()
    modules: list[str] = []
    for value in values or ():
        key = str(value or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            modules.append(key)
    return modules


def is_module_feature_flag(module_or_feature_key: str) -> bool:
    """Dotted keys like office_ai.tasks are feature flags, not registry modules."""
    key = str(module_or_feature_key or "").strip().lower()
    if "." not in key:
        return False
    parent, _, feature = key.partition(".")
    if not parent or not feature or "." in feature:
        return False
    definition = get_module_definition(parent)
    return definition is not None and feature in definition.features


def parent_module_key(module_or_feature_key: str) -> str:
    key = str(module_or_feature_key or "").strip().lower()
    if is_module_feature_flag(key):
        return key.partition(".")[0]
    return key


def registry_module_keys(values: Iterable[str] | None) -> list[str]:
    """Return only real module keys (strip dotted feature flags)."""
    result: list[str] = []
    seen: set[str] = set()
    for value in _normalize_modules(values):
        if is_module_feature_flag(value):
            continue
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def get_default_modules_for_org_type(organization_type: str | None) -> list[str]:
    normalized = normalize_organization_type(organization_type)
    return list(DEFAULT_MODULES_BY_ORG_TYPE.get(normalized, ()))


def get_module_definition(module_key: str) -> ModuleDefinition | None:
    return MODULE_REGISTRY.get(str(module_key or "").strip().lower())


def derive_enabled_modules(
    *,
    organization_type: str | None,
    explicit_modules: Iterable[str] | None = None,
) -> list[str]:
    modules = _normalize_modules(explicit_modules)
    if modules:
        return modules
    return get_default_modules_for_org_type(organization_type)


def require_module_access(
    *,
    module_key: str,
    organization_type: str | None,
    enabled_modules: Iterable[str] | None,
    app_key: str | None,
) -> ModuleDefinition:
    key = str(module_key or "").strip().lower()
    definition = get_module_definition(key)
    if definition is None:
        raise ModuleAccessError(f"Unknown module: {key}")

    normalized_org_type = normalize_organization_type(organization_type, app_key=app_key)
    normalized_app_key = str(app_key or "").strip().lower()
    normalized_modules = set(_normalize_modules(enabled_modules))

    if normalized_org_type not in definition.allowed_organization_types:
        raise ModuleAccessError(f"Module {key} is not available for organization_type={normalized_org_type}")
    if normalized_app_key not in definition.allowed_app_keys:
        raise ModuleAccessError(f"Module {key} is not available for app_key={normalized_app_key}")
    if key not in normalized_modules:
        raise ModuleAccessError(f"Module {key} is not enabled for this tenant")

    return definition


def require_module_feature(
    *,
    module_key: str,
    feature: str,
    organization_type: str | None,
    enabled_modules: Iterable[str] | None,
    app_key: str | None,
    office_ai_features: Iterable[str] | None = None,
) -> ModuleDefinition:
    """Require parent module access plus an optional sub-feature flag."""
    definition = require_module_access(
        module_key=module_key,
        organization_type=organization_type,
        enabled_modules=enabled_modules,
        app_key=app_key,
    )
    feature_key = str(feature or "").strip().lower()
    if feature_key not in definition.features:
        raise ModuleAccessError(f"Unknown feature {feature_key} for module {module_key}")

    normalized_modules = set(_normalize_modules(enabled_modules))
    dotted = f"{module_key}.{feature_key}"
    granular_flags = {
        item.partition(".")[2]
        for item in normalized_modules
        if is_module_feature_flag(item) and item.startswith(f"{module_key}.")
    }
    explicit = [str(item or "").strip().lower() for item in (office_ai_features or ()) if str(item or "").strip()]

    # Opt-in features never inherit from parent-only enablement (ADR-008 / ADR-009 / ADR-014).
    opt_in_features = frozenset(
        {
            ("office_ai", "writeback"),
            ("office_ai", "workflows"),
            ("office_ai", "mis"),
            ("office_ai", "review"),
            ("office_ai", "documents"),
            ("office_ai", "agents"),
        }
    )
    if (module_key, feature_key) in opt_in_features:
        if feature_key in explicit or feature_key in granular_flags:
            return definition
        raise ModuleAccessError(f"Feature {dotted} is not enabled for this tenant")

    if module_key == "office_ai" and explicit:
        if feature_key not in explicit:
            raise ModuleAccessError(f"Feature {dotted} is not enabled for this tenant")
        return definition
    if granular_flags:
        if feature_key not in granular_flags:
            raise ModuleAccessError(f"Feature {dotted} is not enabled for this tenant")
        return definition
    # Parent module alone enables all declared features (except opt-in above).
    return definition


def is_office_ai_writeback_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Return True only when office_ai.writeback is explicitly enabled (default off)."""
    return _is_office_ai_opt_in_feature_enabled(
        "writeback",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_workflows_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Return True only when office_ai.workflows is explicitly enabled (default off)."""
    return _is_office_ai_opt_in_feature_enabled(
        "workflows",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_documents_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Return True only when office_ai.documents is explicitly enabled (default off). ADR-016."""
    return _is_office_ai_opt_in_feature_enabled(
        "documents",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_agents_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Return True only when office_ai.agents is explicitly enabled (default off). ADR-018."""
    return _is_office_ai_opt_in_feature_enabled(
        "agents",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_documents_requests_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Staff missing-doc requests — requires parent office_ai.documents plus office_ai.documents.requests."""
    if not is_office_ai_documents_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        return False
    return _is_office_ai_documents_capability_enabled(
        "requests",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_review_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Return True only when office_ai.review is explicitly enabled (default off). ADR-015."""
    return _is_office_ai_opt_in_feature_enabled(
        "review",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_review_working_papers_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Working papers — requires parent office_ai.review plus office_ai.review.working_papers."""
    if not is_office_ai_review_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        return False
    return _is_office_ai_review_capability_enabled(
        "working_papers",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_review_notes_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Review notes — requires parent office_ai.review plus office_ai.review.notes."""
    if not is_office_ai_review_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        return False
    return _is_office_ai_review_capability_enabled(
        "notes",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_mis_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Return True only when office_ai.mis is explicitly enabled (default off). ADR-014."""
    return _is_office_ai_opt_in_feature_enabled(
        "mis",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_mis_import_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Excel template import — requires parent office_ai.mis plus office_ai.mis.import."""
    if not is_office_ai_mis_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        return False
    return _is_office_ai_mis_capability_enabled(
        "import",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_mis_live_mitrabooks_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Live MitraBooks MIS reads — requires parent office_ai.mis plus office_ai.mis.live_mitrabooks."""
    if not is_office_ai_mis_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        return False
    return _is_office_ai_mis_capability_enabled(
        "live_mitrabooks",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_mis_export_enabled(
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """MIS export actions — requires parent office_ai.mis plus office_ai.mis.export."""
    if not is_office_ai_mis_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        return False
    return _is_office_ai_mis_capability_enabled(
        "export",
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )


def is_office_ai_mis_pack_enabled(
    pack_key: str,
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    """Per-pack enablement via office_ai.mis.pack.<key> in enabled_modules."""
    if not is_office_ai_mis_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        return False
    key = str(pack_key or "").strip().lower()
    if not key:
        return False
    normalized_modules = set(_normalize_modules(enabled_modules))
    dotted = f"office_ai.mis.pack.{key}"
    if dotted in normalized_modules:
        return True
    explicit = {
        str(item or "").strip().lower()
        for item in (office_ai_features or ())
        if str(item or "").strip()
    }
    return f"mis.pack.{key}" in explicit or f"pack.{key}" in explicit


def _is_office_ai_review_capability_enabled(
    capability: str,
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    cap = str(capability or "").strip().lower()
    normalized_modules = set(_normalize_modules(enabled_modules))
    dotted = f"office_ai.review.{cap}"
    if dotted in normalized_modules:
        return True
    explicit = {
        str(item or "").strip().lower()
        for item in (office_ai_features or ())
        if str(item or "").strip()
    }
    return cap in explicit or f"review.{cap}" in explicit


def _is_office_ai_documents_capability_enabled(
    capability: str,
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    cap = str(capability or "").strip().lower()
    normalized_modules = set(_normalize_modules(enabled_modules))
    dotted = f"office_ai.documents.{cap}"
    if dotted in normalized_modules:
        return True
    explicit = {
        str(item or "").strip().lower()
        for item in (office_ai_features or ())
        if str(item or "").strip()
    }
    return cap in explicit or f"documents.{cap}" in explicit


def _is_office_ai_mis_capability_enabled(
    capability: str,
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    cap = str(capability or "").strip().lower()
    normalized_modules = set(_normalize_modules(enabled_modules))
    dotted = f"office_ai.mis.{cap}"
    if dotted in normalized_modules:
        return True
    explicit = {
        str(item or "").strip().lower()
        for item in (office_ai_features or ())
        if str(item or "").strip()
    }
    return cap in explicit or f"mis.{cap}" in explicit


def _is_office_ai_opt_in_feature_enabled(
    feature_key: str,
    *,
    enabled_modules: Iterable[str] | None,
    office_ai_features: Iterable[str] | None = None,
) -> bool:
    if "office_ai" not in set(registry_module_keys(enabled_modules)):
        return False
    normalized_modules = set(_normalize_modules(enabled_modules))
    granular_flags = {
        item.partition(".")[2]
        for item in normalized_modules
        if is_module_feature_flag(item) and item.startswith("office_ai.")
    }
    explicit = {
        str(item or "").strip().lower()
        for item in (office_ai_features or ())
        if str(item or "").strip()
    }
    key = str(feature_key or "").strip().lower()
    return key in granular_flags or key in explicit


def serialize_module_definition(module_key: str, *, enabled: bool) -> dict:
    key = str(module_key or "").strip().lower()
    definition = get_module_definition(key)
    if definition is None:
        raise ModuleAccessError(f"Unknown module: {key}")

    return {
        "module_key": definition.module_key,
        "display_name": definition.display_name,
        "enabled": enabled,
        "minimum_plan": definition.minimum_plan,
        "default_enabled": definition.default_enabled,
        "features": list(definition.features),
        "api_prefix": MODULE_API_PREFIXES.get(definition.module_key),
        "frontend_path": MODULE_FRONTEND_PATHS.get(definition.module_key),
        "nav_group": MODULE_NAV_GROUPS.get(definition.module_key, "Other"),
    }


def get_module_context_for_tenant(
    *,
    organization_type: str | None,
    enabled_modules: Iterable[str] | None,
    app_key: str | None,
    include_available: bool = True,
) -> dict:
    normalized_org_type = normalize_organization_type(organization_type, app_key=app_key)
    normalized_app_key = str(app_key or "").strip().lower()
    enabled_keys = set(registry_module_keys(enabled_modules))

    enabled: list[dict] = []
    available: list[dict] = []
    for module_key, definition in MODULE_REGISTRY.items():
        if normalized_org_type not in definition.allowed_organization_types:
            continue
        if normalized_app_key not in definition.allowed_app_keys:
            continue

        if module_key in enabled_keys:
            enabled.append(serialize_module_definition(module_key, enabled=True))
        elif include_available:
            available.append(serialize_module_definition(module_key, enabled=False))

    return {
        "organization_type": normalized_org_type,
        "app_key": normalized_app_key,
        "enabled_modules": sorted(enabled, key=lambda item: item["module_key"]),
        "available_modules": sorted(available, key=lambda item: item["module_key"]),
        "feature_flags": sorted(
            item for item in _normalize_modules(enabled_modules) if is_module_feature_flag(item)
        ),
    }


def build_navigation_groups(modules: Iterable[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    for module in modules:
        group = str(module.get("nav_group") or "Other")
        grouped.setdefault(group, []).append(module)

    order = {name: index for index, name in enumerate(NAV_GROUP_ORDER)}
    result: list[dict] = []
    for group_name, items in grouped.items():
        sorted_items = sorted(items, key=lambda item: str(item.get("display_name") or item.get("module_key") or ""))
        result.append(
            {
                "group_key": group_name.lower().replace(" ", "_"),
                "display_name": group_name,
                "items": sorted_items,
            }
        )

    return sorted(result, key=lambda group: (order.get(group["display_name"], 999), group["display_name"]))
