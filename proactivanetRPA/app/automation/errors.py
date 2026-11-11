class AutomationError(Exception):
    def __init__(self, paso: str, mensaje: str, reintentable: bool = True):
        super().__init__(mensaje)
        self.paso = paso
        self.mensaje = mensaje
        self.reintentable = reintentable