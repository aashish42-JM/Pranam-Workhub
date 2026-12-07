from django.core.files.storage import Storage, storages


class PrivateMediaStorage(Storage):
    @property
    def _backend(self):
        return storages["private_media"]

    def _open(self, name, mode="rb"):
        return self._backend.open(name, mode)

    def _save(self, name, content):
        return self._backend.save(name, content)

    def delete(self, name):
        return self._backend.delete(name)

    def exists(self, name):
        return self._backend.exists(name)

    def listdir(self, path):
        return self._backend.listdir(path)

    def size(self, name):
        return self._backend.size(name)

    def path(self, name):
        return self._backend.path(name)

    def url(self, name):
        raise ValueError("Private media is available only through authorized views.")

    def __getattr__(self, name):
        return getattr(self._backend, name)


def private_media_storage():
    return PrivateMediaStorage()
