import threading
import time

from services.eventos_nuvem import montar_evento

INTERVALO_S = 5


class Outbox:
    """Padrao outbox: o evento de cada decisao do 2PC e gravado no MESMO salvar()
    que grava a decisao. Assim, ou os dois ficam em disco, ou nenhum fica. Uma
    thread publica os eventos pendentes no SNS e so os apaga depois que a
    publicacao deu certo. Se a coordenadora cair entre decidir e publicar, ou se a
    nuvem estiver fora do ar, o evento continua no arquivo e e publicado depois.

    A entrega passa a ser "pelo menos uma vez" (pode publicar de novo se cair logo
    apos publicar e antes de apagar); a Lambda gerar-comprovante ja e idempotente."""

    def __init__(self, id_agencia, relogio, registro, estado, eventos_nuvem):
        self.id_agencia = id_agencia
        self.relogio = relogio
        self.registro = registro
        self.estado = estado
        self.eventos_nuvem = eventos_nuvem
        self._publicando = threading.Lock()

    def registrar(self, coord: dict) -> None:
        """Chamado com o lock do estado seguro, ANTES do salvar() da decisao."""
        if self.eventos_nuvem.ativo:
            self.estado.outbox[coord["txId"]] = montar_evento(coord, self.id_agencia)

    def publicar_pendentes(self) -> None:
        if not self._publicando.acquire(blocking=False):
            return  # outra thread ja esta publicando
        try:
            with self.estado.lock:
                pendentes = list(self.estado.outbox.values())
            for evento in pendentes:
                # Publica sem segurar o lock: a chamada de rede pode levar ate 2s
                if not self.eventos_nuvem.publicar(evento):
                    return  # nuvem fora do ar: tenta tudo de novo na proxima rodada
                with self.estado.lock:
                    self.estado.outbox.pop(evento["txId"], None)
                    self.estado.salvar()
        finally:
            self._publicando.release()

    def publicar_agora(self) -> None:
        threading.Thread(target=self.publicar_pendentes, name="outbox-agora", daemon=True).start()

    def iniciar(self, intervalo_s=INTERVALO_S) -> None:
        with self.estado.lock:
            pendentes = len(self.estado.outbox)
        if pendentes:
            self.registro.registrar("OUTBOX_PENDENTES_AO_SUBIR", self.relogio.evento_local(), {"quantidade": pendentes})

        def laco():
            while True:
                try:
                    self.publicar_pendentes()
                except Exception as erro:
                    print(f"[outbox] falha ao publicar eventos pendentes: {erro!r}", flush=True)
                time.sleep(intervalo_s)

        threading.Thread(target=laco, name=f"outbox-agencia-{self.id_agencia}", daemon=True).start()
