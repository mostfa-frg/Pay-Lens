"""Local Swagger entry point. Keep production on app.main:app."""

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.main import app as ai_app

app = FastAPI(
    title="PayLens AI - Development",
    redoc_url=None,
    swagger_ui_parameters={"validatorUrl": None},
)


def custom_openapi():
    if app.openapi_schema is None:
        schema = get_openapi(
            title="PayLens AI", version=ai_app.version, routes=ai_app.routes
        )
        schema.setdefault("components", {})["securitySchemes"] = {
            "ChatAssertion": {"type": "http", "scheme": "bearer"},
            "ServiceToken": {
                "type": "apiKey",
                "in": "header",
                "name": "X-Service-Token",
            },
        }
        schema["security"] = [{"ServiceToken": []}]
        schema["paths"]["/v1/chat"]["post"]["security"] = [
            {"ServiceToken": [], "ChatAssertion": []}
        ]
        # Swagger's Authorize button supplies the token for every operation.
        for path in schema["paths"].values():
            for op in path.values():
                if "parameters" in op:
                    op["parameters"] = [
                        p
                        for p in op["parameters"]
                        if p.get("name", "").lower() != "x-service-token"
                    ]
        app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi
app.mount("/", ai_app)
