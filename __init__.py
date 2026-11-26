def classFactory(iface):  # noqa: N802
    from .plugin import RgisMosRegPlugin

    return RgisMosRegPlugin(iface)
