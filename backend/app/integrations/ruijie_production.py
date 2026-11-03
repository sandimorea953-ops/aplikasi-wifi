"""Production boundary only. No HTTP client, gateway configuration or write API."""


class ProductionProvisioningDisabled(Exception):
    pass


class ProductionRuijieProvisioner:
    def prepare(self, *args, **kwargs):
        # Environment flags never grant permission to create a real voucher.
        raise ProductionProvisioningDisabled("Production Ruijie is not implemented or authorized")
