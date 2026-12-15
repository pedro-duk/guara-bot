import logging
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath

from telegram import Update
from telegram.ext import ContextTypes

from utils.mongodb import find_user, update_user

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGE_FOLDER = PROJECT_ROOT / "assets" / "poketipo-images" / "WEBP"
VALID_EXTENSION = ".webp"
POKETIPO_TIMEZONE = timezone(timedelta(hours=-3))


def generate_poketipos() -> tuple[str, str] | None:
    """Choose two random image paths relative to the project root."""
    if not IMAGE_FOLDER.is_dir():
        logging.error("Generate_poketipos: image directory does not exist")
        return None

    images = [
        path
        for path in IMAGE_FOLDER.iterdir()
        if path.is_file() and path.suffix.lower() == VALID_EXTENSION
    ]
    if not images:
        logging.error("Generate_poketipos: no images found")
        return None

    return (
        random.choice(images).relative_to(PROJECT_ROOT).as_posix(),
        random.choice(images).relative_to(PROJECT_ROOT).as_posix(),
    )


def _resolve_poketipo_path(stored_path: str) -> Path | None:
    """Resolve a saved image path inside the project, rejecting outside paths."""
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


def _resolve_existing_poketipos(
    stored_paths: tuple[str, str],
) -> tuple[Path, Path] | None:
    """Return both resolved images only if both files are available."""
    first_path = _resolve_poketipo_path(stored_paths[0])
    second_path = _resolve_poketipo_path(stored_paths[1])
    if (
        first_path is None
        or second_path is None
        or not first_path.is_file()
        or not second_path.is_file()
    ):
        return None
    return first_path, second_path


async def command_poketipo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Reuse today's images or generate, save, and send a new pair."""
    user_id = update.message.from_user.id
    user_name = update.message.from_user.name
    user_data = find_user(user_name=user_name, user_id_to_search=user_id)

    if not user_data:
        await update.message.reply_text(
            "ERRO: Não foi encontrado usuário (checar logs)."
        )
        return

    timestamp_poketipo = user_data["timestamp_poketipo"]
    if timestamp_poketipo.tzinfo is None:
        timestamp_poketipo = timestamp_poketipo.replace(tzinfo=timezone.utc)

    now = datetime.now(POKETIPO_TIMEZONE)
    is_today = timestamp_poketipo.astimezone(POKETIPO_TIMEZONE).date() == now.date()
    stored_paths = (
        user_data["poketipo_path_1"],
        user_data["poketipo_path_2"],
    )
    poketipo_paths = (
        _resolve_existing_poketipos(stored_paths) if is_today else None
    )

    if poketipo_paths is not None:
        relative_paths = tuple(
            path.relative_to(PROJECT_ROOT).as_posix() for path in poketipo_paths
        )
        if relative_paths != stored_paths:
            user_data["poketipo_path_1"], user_data["poketipo_path_2"] = relative_paths
            update_user(user_data)
    else:
        generated_paths = generate_poketipos()
        if generated_paths is None:
            await update.message.reply_text(
                "ERRO: Não foi encontrado imagens (checar logs)."
            )
            return

        user_data["poketipo_path_1"], user_data["poketipo_path_2"] = generated_paths
        if not is_today:
            user_data["timestamp_poketipo"] = datetime.now(timezone.utc)
        update_user(user_data)

        poketipo_paths = _resolve_existing_poketipos(generated_paths)
        if poketipo_paths is None:
            logging.error("Generated poketipo images could not be resolved")
            await update.message.reply_text(
                "ERRO: Não foi possível acessar as imagens (checar logs)."
            )
            return

    start_msg_text = (
        "Seus poketipos já foram gerados hoje. Aqui estão eles:"
        if is_today
        else f"Gerando os poketipos de {user_name}:"
    )
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=start_msg_text,
        reply_to_message_id=update.message.id,
    )

    try:
        for image_path in poketipo_paths:
            await context.bot.send_document(
                chat_id=update.effective_chat.id,
                document=str(image_path),
                reply_to_message_id=update.message.id,
            )
    except Exception as error:
        await update.message.reply_text(f"Failed to send file. Error: {error}")
