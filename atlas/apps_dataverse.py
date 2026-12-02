"""Microsoft Dataverse's environment-bound sales record connection and permitted operations."""

from atlas.apps_entry import ApiRoute, App, AppSetting, EsoteriasApp

DATAVERSE_APPS: tuple[App, ...] = (
    App(
        id="dataverse",
        name="Microsoft Dataverse",
        what="Sales records in your Dynamics 365 or Power Apps environment",
        shelf="crm",
        connects_by="sign_in",
        route=ApiRoute(
            base="https://organization.crm.dynamics.com/api/data/v9.2",
            hosts=("organization.crm.dynamics.com",),
            sign_in=EsoteriasApp(
                "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize",
                "https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
                (),
                ("ATLAS_DATAVERSE_CLIENT_ID", "ATLAS_DATAVERSE_CLIENT_SECRET"),
            ),
            response_bytes=2_000_000,
        ),
        settings=(
            AppSetting(
                "environment",
                "Environment Web API endpoint",
                "From Power Apps Settings → Developer resources. Commercial Microsoft cloud only.",
                "text",
                "before_sign_in",
                identity=True,
            ),
            AppSetting(
                "tenant",
                "Microsoft Entra tenant ID",
                "The directory's tenant UUID, from your Microsoft administrator.",
                "text",
                "before_sign_in",
                identity=True,
            ),
        ),
        reads="your identity, sales table definitions, columns and selected sales records",
        may_change="Sales records you ask to create or update, with concurrency checks",
        who_signed_in=None,
        free=(
            "get_identity",
            "list_tables",
            "get_table",
            "get_columns",
            "query_records",
            "get_record",
        ),
        changes=("create_record", "update_record"),
        only_listed=True,
    ),
)
