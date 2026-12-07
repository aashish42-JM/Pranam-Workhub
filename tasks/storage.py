from pranam_workhub.storage import PrivateMediaStorage


class TaskAttachmentStorage(PrivateMediaStorage):
    pass


def task_attachment_storage():
    return TaskAttachmentStorage()
