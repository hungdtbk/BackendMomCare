from pathlib import Path

from firebase_admin import App, credentials, firestore, get_app, initialize_app


def initialize_firebase(credentials_path: str) -> App:
    try:
        return get_app()
    except ValueError:
        pass

    credential_file = Path(credentials_path)
    if credential_file.is_file():
        credential = credentials.Certificate(str(credential_file))
        return initialize_app(credential)

    return initialize_app()


def get_firestore_client(firebase_app: App) -> firestore.Client:
    return firestore.client(app=firebase_app)
