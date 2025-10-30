import os
from dotenv import load_dotenv
import logging

# Load environment variables from .env file (for local testing)
load_dotenv()

import discord
from telegram import Bot
import asyncio
from deep_translator import GoogleTranslator

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration from environment variables
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')
DISCORD_CHANNEL_IDS = os.getenv('DISCORD_CHANNEL_IDS', '').split(',')

# Validate configuration
if not DISCORD_TOKEN or not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
    logger.error("❌ Missing required environment variables!")
    logger.error("Please check your .env file has: DISCORD_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID")
    exit(1)

# Initialize Telegram bot
telegram_bot = None

# Discord bot setup
intents = discord.Intents.default()
intents.message_content = True
discord_client = discord.Client(intents=intents)

def translate_message(text, target_lang='ru', max_retries=3):
    """
    Translate text to target language with retry logic and fallbacks
    Returns translated text or original if translation fails
    """
    if not text or not text.strip():
        return "[Empty message]"
    
    # Limit text length to avoid API issues
    text_to_translate = text[:1000] if len(text) > 1000 else text
    
    for attempt in range(max_retries):
        try:
            translator = GoogleTranslator(source='auto', target=target_lang)
            translated = translator.translate(text_to_translate)
            return translated if translated else text_to_translate
        except Exception as e:
            logger.warning(f"Translation attempt {attempt + 1} failed: {e}")
            if attempt == max_retries - 1:
                # Last attempt failed, return original
                return f"[Translation unavailable: {text_to_translate}]"
            # Wait before retry
            asyncio.sleep(1)
    
    return text_to_translate

async def send_to_telegram(message_content, author, channel_name, attachments=None):
    """
    Send formatted message to Telegram with translations and error handling
    """
    try:
        # Handle empty messages
        if not message_content or not message_content.strip():
            if not attachments:
                logger.info("⚠️ Empty message with no attachments, skipping")
                return
            message_content = "[No text content]"
        
        # Clean and truncate message if too long
        clean_message = message_content.strip()[:1000]
        
        # Translate to Russian with fallback
        logger.info("🔄 Translating message...")
        russian_translation = translate_message(clean_message, 'ru')
        
        # Format the message
        formatted_message = (
            f"🔔 Discord Alert from #{channel_name}\n"
            f"👤 Author: {author}\n\n"
            f"English: {clean_message}\n\n"
            f"Русский: {russian_translation}"
        )
        
        # Handle message length limits (Telegram max: 4096 chars)
        if len(formatted_message) > 4000:
            formatted_message = formatted_message[:3900] + "\n\n... [Message truncated]"
        
        # Send to Telegram using async method
        async with telegram_bot:
            await telegram_bot.send_message(
                chat_id=int(TELEGRAM_CHAT_ID),
                text=formatted_message
            )
        
        logger.info(f"✅ Message forwarded to Telegram from #{channel_name}")
        
        # Send attachments if any
        if attachments:
            await send_attachments_to_telegram(attachments, channel_name)
        
    except ValueError as e:
        logger.error(f"❌ Invalid chat ID format: {e}")
    except Exception as e:
        logger.error(f"❌ Error sending to Telegram: {e}")
        # Try to send a simple error notification
        try:
            async with telegram_bot:
                await telegram_bot.send_message(
                    chat_id=int(TELEGRAM_CHAT_ID),
                    text=f"⚠️ Failed to forward message from #{channel_name}\nError: {str(e)[:100]}"
                )
        except:
            logger.error("Failed to send error notification")

async def send_attachments_to_telegram(attachments, channel_name):
    """
    Send attachments (images, files) to Telegram
    """
    try:
        async with telegram_bot:
            for attachment in attachments[:5]:  # Limit to 5 attachments
                try:
                    # Check file size (Telegram limits: 50MB for files, 10MB for photos)
                    if attachment.size > 50 * 1024 * 1024:
                        await telegram_bot.send_message(
                            chat_id=int(TELEGRAM_CHAT_ID),
                            text=f"📎 Attachment too large: {attachment.filename} ({attachment.size / 1024 / 1024:.1f}MB)"
                        )
                        continue
                    
                    # Send based on content type
                    if attachment.content_type and attachment.content_type.startswith('image'):
                        await telegram_bot.send_photo(
                            chat_id=int(TELEGRAM_CHAT_ID),
                            photo=attachment.url,
                            caption=f"📷 From #{channel_name}"
                        )
                    elif attachment.content_type and attachment.content_type.startswith('video'):
                        await telegram_bot.send_video(
                            chat_id=int(TELEGRAM_CHAT_ID),
                            video=attachment.url,
                            caption=f"🎥 From #{channel_name}"
                        )
                    else:
                        # Send as document for other file types
                        await telegram_bot.send_document(
                            chat_id=int(TELEGRAM_CHAT_ID),
                            document=attachment.url,
                            caption=f"📎 {attachment.filename}"
                        )
                    
                    logger.info(f"✅ Sent attachment: {attachment.filename}")
                    
                except Exception as e:
                    logger.warning(f"⚠️ Failed to send attachment {attachment.filename}: {e}")
                    # Send link as fallback
                    await telegram_bot.send_message(
                        chat_id=int(TELEGRAM_CHAT_ID),
                        text=f"📎 Attachment link: {attachment.url}"
                    )
    except Exception as e:
        logger.error(f"❌ Error sending attachments: {e}")

@discord_client.event
async def on_ready():
    global telegram_bot
    try:
        # Initialize Telegram bot after Discord is ready
        telegram_bot = Bot(token=TELEGRAM_BOT_TOKEN)
        logger.info(f'🤖 Discord bot logged in as {discord_client.user}')
        logger.info(f'📊 Monitoring {len(discord_client.guilds)} server(s)')
        
        # Test Telegram connection
        async with telegram_bot:
            bot_info = await telegram_bot.get_me()
            logger.info(f'📱 Telegram bot initialized: @{bot_info.username}')
    except Exception as e:
        logger.error(f"❌ Failed to initialize Telegram bot: {e}")
        logger.error("Bot will continue but Telegram forwarding may not work")

@discord_client.event
async def on_message(message):
    try:
        # Ignore bot's own messages
        if message.author == discord_client.user:
            return
        
        # Check if message contains @everyone or @here
        if '@everyone' not in message.content and '@here' not in message.content:
            return
        
        # Optional: Filter by specific channels if configured
        if DISCORD_CHANNEL_IDS[0] and str(message.channel.id) not in DISCORD_CHANNEL_IDS:
            return
        
        logger.info(f"📨 Alert message detected in #{message.channel.name}")
        
        # Extract attachments info
        attachments = list(message.attachments) if message.attachments else None
        
        # Forward to Telegram
        await send_to_telegram(
            message_content=message.content,
            author=str(message.author),
            channel_name=message.channel.name,
            attachments=attachments
        )
        
    except Exception as e:
        logger.error(f"❌ Error in on_message handler: {e}")
        # Bot continues running even if one message fails

@discord_client.event
async def on_error(event, *args, **kwargs):
    """Handle Discord errors gracefully"""
    logger.error(f"❌ Discord error in {event}: {args}")

# Run the bot with error handling
if __name__ == '__main__':
    try:
        if not DISCORD_TOKEN:
            logger.error("❌ DISCORD_TOKEN not found in environment variables")
            exit(1)
        
        logger.info("🚀 Starting bot...")
        discord_client.run(DISCORD_TOKEN)
        
    except discord.LoginFailure:
        logger.error("❌ Invalid Discord token. Please check your DISCORD_TOKEN in .env")
    except KeyboardInterrupt:
        logger.info("⏹️ Bot stopped by user")
    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        logger.error("Bot will attempt to restart...")