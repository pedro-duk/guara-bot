import random
from io import BytesIO
from pathlib import Path, PurePosixPath, PureWindowsPath
from classes.user import User

from PIL import Image

# Don't change this - needs to be before telegram calls
from dotenv import load_dotenv

from telegram import Update
from telegram.ext import (
    ContextTypes,
)

from utils.mongodb import *

from datetime import datetime, timedelta, timezone

# Path to folder with images
PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGE_FOLDER = PROJECT_ROOT / "assets" / "poketipo-images" / "WEBP"

# Supported image extensions
VALID_EXTENSIONS = ".webp"


# Gera os poketipos aleatórios a partir das imagens que já existem na pasta webp
def generate_poketipos():
    # Ensure the directory exists
    if not IMAGE_FOLDER.is_dir():
        logging.error("Generate_poketipos: diretório não existe")
        return None

    # List all files in the folder that match valid image extensions
    images = [
        path
        for path in IMAGE_FOLDER.iterdir()
        if path.is_file() and path.name.lower().endswith(VALID_EXTENSIONS)
    ]

    if not images:
        logging.error("Generate_poketipos: Não encontrou imagens")
        return None

    # Pick a random image filename
    return tuple(
        image.relative_to(PROJECT_ROOT).as_posix()
        for image in (random.choice(images), random.choice(images))
    )


def _resolve_poketipo_path(stored_path):
    path = Path(stored_path)
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(PROJECT_ROOT)
        except ValueError:
            return None
    else:
        if PureWindowsPath(stored_path).is_absolute():
            return None
        relative_path = PurePosixPath(stored_path.replace("\\", "/"))
        if relative_path.is_absolute() or ".." in relative_path.parts:
            return None
        path = Path(*relative_path.parts)

    resolved_path = (PROJECT_ROOT / path).resolve()
    try:
        resolved_path.relative_to(PROJECT_ROOT)
    except ValueError:
        return None
    return resolved_path


async def command_poketipo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Achar os dados usuário (comando cria novo se não tiver um)
    user_id = update.message.from_user.id
    user_name = update.message.from_user.name
    user_data = find_user(user_name=user_name, user_id_to_search=user_id)

    if not user_data:
        await update.message.reply_text(
            "ERRO: Não foi encontrado usuário (checar logs)."
        )
        return

    # Verificar se usuário já fez poketipo HOJE
    timestamp_poketipo = user_data["timestamp_poketipo"]
    if timestamp_poketipo.tzinfo is None:
        timestamp_poketipo = timestamp_poketipo.replace(tzinfo=timezone.utc)

    gmt_minus_3 = timezone(timedelta(hours=-3))
    is_today = timestamp_poketipo.astimezone(gmt_minus_3).date() == datetime.now(
        gmt_minus_3
    ).date()

    if not is_today:
        # Gerar tipos e atualizar
        poketipos = generate_poketipos()
        if not poketipos:
            await update.message.reply_text(
                "ERRO: Não foi encontrado imagens (checar logs)."
            )
            return

        user_data["poketipo_path_1"], user_data["poketipo_path_2"] = poketipos
        user_data["timestamp_poketipo"] = datetime.now(timezone.utc)

        update_user(user_data)
        poketipo_paths = [_resolve_poketipo_path(path) for path in poketipos]
    else:
        stored_paths = (
            user_data["poketipo_path_1"],
            user_data["poketipo_path_2"],
        )
        poketipo_paths = [
            _resolve_poketipo_path(stored_path) for stored_path in stored_paths
        ]

        if not all(path is not None and path.is_file() for path in poketipo_paths):
            poketipos = generate_poketipos()
            if not poketipos:
                await update.message.reply_text(
                    "ERRO: Não foi encontrado imagens (checar logs)."
                )
                return

            user_data["poketipo_path_1"], user_data["poketipo_path_2"] = poketipos
            poketipo_paths = [_resolve_poketipo_path(path) for path in poketipos]
            update_user(user_data)
        else:
            relative_paths = [
                path.relative_to(PROJECT_ROOT).as_posix() for path in poketipo_paths
            ]
            if tuple(relative_paths) != stored_paths:
                user_data["poketipo_path_1"], user_data["poketipo_path_2"] = (
                    relative_paths
                )
                update_user(user_data)

    # Enviar mensagem inicial
    start_msg_text = (
        "Seus poketipos já foram gerados hoje. Aqui estão eles:"
        if is_today
        else f"Gerando os poketipos de {update.message.from_user.name}:"
    )
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=start_msg_text,
        reply_to_message_id=update.message.id,
    )

    try:
        # Enviar ambos poketipos
        for image_path in poketipo_paths:
            await context.bot.send_document(
                chat_id=update.effective_chat.id,
                document=str(image_path),
                reply_to_message_id=update.message.id,
            )
    except Exception as e:
        await update.message.reply_text(f"Failed to send file. Error: {e}")
