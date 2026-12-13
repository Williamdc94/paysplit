from rest_framework.routers import DefaultRouter

from .views import SavingsWalletViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("wallets", SavingsWalletViewSet, basename="wallet")

urlpatterns = router.urls
