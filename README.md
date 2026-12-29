# Game-Shelf

See all your Steam, GOG, Epic and Battle.net games in one place, and install, play or remove them through their own launchers.

<img width="1349" height="911" alt="Game-Shelf showing a game library" src="https://github.com/user-attachments/assets/d9136d45-a6de-4652-a95c-cad727f07633" />


- **Find games** by store, genre, developer, time played, review score, size and more, and save the views you like.
- **Organize them** with favorites and your own categories, starting from your Steam collections and GOG tags. Note how far you got and your own score, and hide games you don't want to see.
- **Find something to play** by features such as co-op or controller support, by tags, or by age rating.
- **Add other games** that aren't from these stores.
- **Keep a wishlist** with the price you want to pay, and check it for deals. Bring in your Steam and GOG wishlists, and see which games you already own elsewhere.
- **See giveaways**: games you can claim for free right now.

## Get started

1. Download `Game-Shelf.exe` from the [Releases page](https://github.com/davidasheets/game-shelf/releases).
2. Put it in a folder of its own, such as `D:\Games\Game-Shelf`, and open it.

It needs 64-bit Windows 10 or 11, and shows the games of whichever launchers are on your PC. The exe isn't signed, so Windows may warn you the first time you open it.

**To update**, choose "Update and restart" when Game-Shelf tells you there's a new version. Versions up to 1.2.0 can't do that yet: close Game-Shelf and replace the exe yourself. **To back up or move it**, take the `Game-Shelf-data` folder beside the exe along: it holds your categories, statuses, scores, views, wishlist and settings.

## Your privacy

Game-Shelf runs on your PC and has no account of its own. It reads the files your launchers keep, never changes them, and never asks for a password. Your whole library is never sent anywhere. Some features do look things up online, such as prices, reviews and covers, and it asks GitHub for new versions when it starts, which you can turn off in Settings; [the notes](https://github.com/davidasheets/game-shelf/blob/main/DEV-NOTES.md) say what each one sends.

Don't share your `Game-Shelf-data` folder: it holds your library and store account numbers.

## If something goes wrong

- **A game is missing:** open that store's launcher so it updates its own list, then press Refresh.
- **A launcher isn't found:** open "Stores and accounts" in the settings menu.
- **Anything else:** `log.txt` in `Game-Shelf-data` says what happened.

## More

[DEV-NOTES.md](https://github.com/davidasheets/game-shelf/blob/main/DEV-NOTES.md) explains every feature in detail, and how to build, test and release Game-Shelf.

Prices come from [CheapShark](https://www.cheapshark.com), giveaways from Epic, Steam and [GamerPower](https://www.gamerpower.com), and save locations from [PCGamingWiki](https://www.pcgamingwiki.com) through the [Ludusavi manifest](https://github.com/mtkennerly/ludusavi-manifest).

Game-Shelf isn't made or endorsed by Valve, GOG, Epic Games, Blizzard, Amazon, Microsoft, PCGamingWiki, CheapShark or GamerPower. Their names and all cover art belong to their owners.

Free under the [MIT license](https://github.com/davidasheets/game-shelf/blob/main/LICENSE.txt). The licenses of the parts inside the exe are under "About and licenses" in the settings menu.
