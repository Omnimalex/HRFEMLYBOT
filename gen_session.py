"""Run once locally to create SESSION_STRING for the assistant account."""
import asyncio

from pyrogram import Client


async def main():
    api_id = int(input("API_ID: "))
    api_hash = input("API_HASH: ")
    async with Client("gen", api_id, api_hash, in_memory=True) as app:
        print("\nSESSION_STRING (kisi ko mat dena):\n")
        print(await app.export_session_string())


asyncio.run(main())
