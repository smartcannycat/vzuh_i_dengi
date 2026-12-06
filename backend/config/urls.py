from django.conf import settings
from django.contrib import admin
from django.db import DatabaseError, connection
from django.urls import path
from ninja import NinjaAPI, Schema

from backend.api.administration import router as administration_router
from backend.api.analytics import router as analytics_router
from backend.api.manager import branches, orders
from backend.api.session import router as session_router

api = NinjaAPI(
    title="Вжух и Суши",
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
)


class Health(Schema):
    database: str


@api.get("/health", response={200: Health, 503: Health})
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return 503, {"database": "unavailable"}
    return 200, {"database": "ok"}


api.add_router("/v1", session_router)
api.add_router("/v1/admin", administration_router)
api.add_router("/v1/orders", orders)
api.add_router("/v1/branches", branches)
api.add_router("/v1/branches", analytics_router)

admin.site.site_header = "FreshCore · Администрирование"
admin.site.site_title = "FreshCore Admin"
admin.site.index_title = "Управление каталогом, заказами и пользователями"

urlpatterns = [path("admin/", admin.site.urls), path("api/", api.urls)]
