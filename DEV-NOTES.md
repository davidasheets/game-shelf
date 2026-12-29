# Notes on Game-Shelf

How each feature works, where things are saved, and how to build, test and release it. The [README](README.md) is the short version.

- [Run it from the code](#run-it-from-the-code)
- [Build the exe](#build-the-exe)
- [The exe](#the-exe)
- [Privacy and accounts](#privacy-and-accounts)
- [The library](#the-library)
- [Views, filters and categories](#views-filters-and-categories)
- [Playing, installing and saves](#playing-installing-and-saves)
- [Reviews and sizes](#reviews-and-sizes)
- [Wishlist and giveaways](#wishlist-and-giveaways)
- [Updates and saved data](#updates-and-saved-data)
- [How the code is divided](#how-the-code-is-divided)
- [Tests](#tests)
- [Releasing a version on GitHub](#releasing-a-version-on-github)
- [License of the parts](#license-of-the-parts)

## Run it from the code

This is for trying out changes, and needs Python 3. It opens in your browser and keeps separate data in `data`. Where this page mentions `data` below, the exe uses the `Game-Shelf-data` folder beside it.

**Start:** double-click `Start Game-Shelf.bat`. It stops by itself about five minutes after you close the page.

**Stop now:** double-click `Stop Game-Shelf.bat`.

## Build the exe

    py standalone\build.py

This makes `standalone\Game-Shelf.exe`. It needs Python 3, 64-bit Windows and the C# compiler that comes with Windows, and internet the first time, to download Microsoft's WebView2 files from NuGet; their fingerprints are checked. To use your own build, close Game-Shelf and copy the exe over the one in your Game-Shelf folder. Using it doesn't need Python.

## The exe

`standalone\Game-Shelf.exe` is the whole app in one file. Open it and Game-Shelf appears in its own window; closing the window stops it. It keeps everything in a `Game-Shelf-data` folder beside the exe, so move the two together. To update, replace the exe. The exe itself never contains your data; the folder does. It's separate from the copy started with `Start Game-Shelf.bat`: changes in one don't show up in the other.

It needs 64-bit Windows 10 or 11. The window uses Microsoft's WebView2, which is part of Windows 11; without it, Game-Shelf opens in your browser.

`Game-Shelf.exe` is all anyone else needs. It starts with no data, then imports from whichever of Steam, GOG Galaxy, Epic and Battle.net it finds on their PC. Never share the `data` or `Game-Shelf-data` folder: they hold your own library, wishlist and store account numbers. Git is set to skip them.

## Privacy and accounts

- **Where the data comes from:** files the Steam, GOG Galaxy, Epic and Battle.net launchers keep on this PC. They are only read, never changed. No passwords or API keys are used.
- **The page is private to you:** it only answers on this PC, and its address ends in a secret key, so other people and programs on the PC can't simply ask for it. The key is kept in `%LOCALAPPDATA%\Game-Shelf\key.txt`. If you bookmark the page, bookmark the address with the key. Delete that file while Game-Shelf is closed to get a new one.
- **Other sites** are only contacted over https, and never followed to an address without it.
- **Accounts** aren't kept here. Game-Shelf reads what each launcher saved for the account signed in last. "Stores and accounts" in the settings menu shows which account that is, opens the launcher so you can switch, and lets you point to a launcher's folder if it isn't found by itself. That choice is saved in `data/store-settings.json`.

## The library

- **New purchases** appear once that store's launcher has been opened and has updated its own list. Then press Refresh.
- **Games a store no longer lists** stay on the shelf, greyed out and marked NOT AVAILABLE. Game-Shelf remembers every game it has seen in `data/library.json`. Open one to remove it for good.
- **If a launcher isn't on this PC,** the other stores work as usual. If it was here before, Game-Shelf keeps its last known list and says so. To clear that list, open "Stores and accounts" in the settings menu.
- **Show once** (under View options, Games in several stores) matches games by title, ignoring small wording differences (™, "&", 2 or II, GOTY, the word "Edition"). Words like Deluxe, Definitive or Remastered still count. Same-named games stay separate when they were released more than five years apart by different makers, or when a year in the title disagrees. A game installed from two stores keeps an entry for each installed copy.
- **Developers and publishers** whose names differ only in capitals or spaces, such as SEGA and Sega, are shown and filtered as one, spelled the way most of your games have it.
- **Family-share games**: Steam games that are only there because someone in your Steam family shares them are marked "Shared", and their window says by whom. "Family-share games" in View options hides them. With "Show once", Install uses your own copy before a shared one. This comes from Steam's `licensecache` file on your PC; if that can't be read, Game-Shelf warns you once when it is first set up, and newly shared games may show as your own.
- **DLC**: a game's window says how many of its add-ons you own in each store, and opens to list them. Each name is a link that opens in your browser: to the store page for Steam, and to a search for the name on GOG and Epic, whose page addresses aren't kept on your PC. It comes from the stores' own files on your PC. Stores also file things like soundtracks and art books as DLC, and the total can include DLC that is no longer sold.
- **Battle.net** keeps no list of your games, so Game-Shelf works it out from two things on this PC: the licenses and game accounts in Battle.net's log of the last sign-in, and its catalog, which says which game each license is for. A game that is free to play is only listed while it's installed, unless you hold a license for it. So World of Warcraft shows when it's installed or when you own an expansion the catalog names. An older game without a license in the log counts as yours if you have a game account for it, which can also be left from a free test. Games found before stay listed if Battle.net deletes its log or catalog. Battle.net doesn't record time played, purchase dates or DLC. The log also holds your name and account number; Game-Shelf doesn't keep or show those, so it can't tell you when another account is signed in.
- **Custom games**: "Add a custom game" under the gear button is for games that aren't from one of your stores. Choose the program or the folder and Game-Shelf fills in the title, the maker and the size it can work out from the files. The rest is up to you. Covers are looked up by title at Steam, GOG, PCGamingWiki and Wikipedia, and PCGamingWiki also fills in the developer, publisher, release year and genres it knows, while you add or edit a game, or you can use your own picture; the one you choose is saved on this PC. Change or remove it later with Manage in the game's window. Removing it never touches the game's files.
- **Your custom games** are in `data/custom-games.json`, and their covers in `data/covers`.
- **Export all games to CSV** (in the settings menu) saves a list for a spreadsheet, with a row for each copy of a game. It includes every game, whatever filters are on, also family-share games and games that are no longer available. Install sizes that are only an estimate from another store are left out. A title that begins like a formula, such as "-KLAUS-", gets an apostrophe in front so the spreadsheet treats it as text.

## Views, filters and categories

- **Filters** are the boxes on the left. "+ Add filter" adds one for nearly anything Game-Shelf can show: genre, developer, time played, scores, sizes, dates and more. A game has to match every filter that is on. A number such as "2 (3,008)" is how many games match along with your other filters, then how many there are in all. The boxes you add stay when you close Game-Shelf, and it opens with the filters you had on. Click a filter above the games to turn it off.
- **Your saved views** are in `data/views.json`. A view keeps the filters, search, sorting, grouping, columns, cover text and store options.
- **What you were looking at** is in `data/last-view.json`, saved a moment after each change. Game-Shelf opens with it: the filters, sorting, grouping, columns and the saved view that was open. A search is only kept if it's part of that saved view.
- **Favorites** (the hearts) are in `data/favorites.json`. They're separate from categories.
- **Your categories** are saved in `data/categories.json`. They started as a copy of your Steam collections and GOG Galaxy tags; changes here don't go back to the launchers.
- **Manage categories** lists your own categories first, then the ones imported from your stores, with the store beside each. An imported category stays in that section if you rename it.
- **Import from stores** (under Manage categories) adds what is new since the last import. It never removes anything, follows categories you renamed, and doesn't bring back games you took out. A category you deleted does come back, so hide it instead.
- **Epic collections:** the Epic launcher deletes its local copy of a collection when you change it, and saves it again when you view it. If an import says one couldn't be read, open it in Epic and import again.
- **Hidden categories** and the import history are in `data/category-info.json`. Back up the whole `data` folder to keep everything.

## Playing, installing and saves

- **Manage**, beside Play in a game's view, has everything else: open it in its store, its game and save folders, a loader, PCGamingWiki and uninstall. GOG Galaxy has no link that starts an uninstall, so "Uninstall in GOG" opens the game's page there. After you press Uninstall, a bar shows how much of the game's folder is gone, and the view closes once the store has removed the game. Installing works the same way: after you press Install (or start it in the store with the game open here), a bar shows how far it is, and the view closes when the game is ready. For Steam it adds up the pieces Steam has finished downloading; for GOG and Epic the bar compares the folder with the full size in the log that store keeps.
- **Battle.net** ignores commands while it's starting. So Game-Shelf opens it, waits up to a minute until its log says someone is signed in, and repeats the command until the log says it was taken. Install opens the game's page in Battle.net and brings its window to the front; right after an uninstall, that page can still say Play until you press it; the bar then follows the log of Battle.net's helper. Uninstall asks first, then runs the uninstaller Windows has on record for that game.
- **Loaders** (a script extender or mod manager that Play starts in place of a game) are in `data/loaders.json`, one per installed copy.
- **Save folders** come from [PCGamingWiki](https://www.pcgamingwiki.com), through the [Ludusavi manifest](https://github.com/mtkennerly/ludusavi-manifest). The full list is downloaded to `data/save-locations.json` and checked for updates weekly. "Refresh PCGamingWiki save information" in the settings menu downloads it again right away. Lookups happen on this PC, so your game list isn't sent anywhere. The PCGamingWiki button uses the same list to find a game's page, or searches the wiki if the game isn't listed.

## Reviews and sizes

- **Reviews and critic scores** come from Steam's and GOG Galaxy's own files. "Get Steam reviews for other stores' games" in the settings menu fills in the games you don't own on Steam: it sends Steam their Steam numbers, or their titles where no number is known, and saves the scores in `data/steam-reviews.json`. It only runs when you click it.
- **Install size** shows how much room a game needs, as a column, cover text, sort or group; installed games show what they really take. Steam keeps this on your PC. For GOG, press "Get install sizes for GOG games" in the settings menu, which downloads a small public file per game from GOG and saves the sizes in `data/install-sizes.json`. Pressing it again only fetches games with a new version, or where the add-ons you own have changed. GOG sizes include every add-on you own, so installing without some of them takes less. Epic only writes a size in its log once you point at the game in its launcher, so Game-Shelf picks those up as you browse there. A "~" means the store gave no size, so it is taken from another copy of the same game, usually in another store.
- **Folder sizes** of installed games are in `data/folder-sizes.json`, because GOG and Epic don't record them. Game-Shelf measures the folders again in the background each time it starts.

## Wishlist and giveaways

- **Wishlist**: its own page, beside My games. Search for a game to add it, set the price you want to pay, and press "Check deals" or "Check all". Prices come from [CheapShark](https://www.cheapshark.com), in US dollars, and cover Steam, GOG, Epic and other shops. A popup says when a price is reached, and again only if it rises and drops once more. "Check prices once a day while Game-Shelf is open" is off unless you turn it on. CheapShark sees the titles you search for and the games you check, never your library. "Open on Steam" (or GOG or Epic: choose with "Default store" at the top) opens the game there, by a search for its title when its exact page isn't known. "Open deal" goes through CheapShark's own link, which is their condition for using the prices. The small pictures come from the shops' picture servers.
- **Your wishlist** is in `data/wishlist.json`, with the prices found last.
- **Giveaways**: its own page, listing games you can claim for free now from Epic, Steam and GOG, with "Other shops" below. "Claim" opens the shop's site, where you sign in and claim it yourself. The game then shows as yours once that store's launcher has noticed, which for Epic can take 40 minutes unless you click on the launcher's window. "Open on Steam" (or GOG or Epic, the same default store as the wishlist) shows the game there, by a search for its title when its exact page isn't known. The number beside Giveaways is how many you can still claim, and a dot means some are new. It looks once a day while Game-Shelf is open, and again when an Epic giveaway starts or ends; a box at the bottom of the page turns that off. The lists come from Epic, Steam and [GamerPower](https://www.gamerpower.com), and nothing about you or your games is sent to them. Epic's list is one its store uses rather than an official service, so it could change. Amazon Luna has only a button to its page, because Game-Shelf can't read its list.
- **Giveaways** found last, and the ones you hid, are in `data/giveaways.json`.

## Updates and saved data

Every data file starts with the version of its format, such as `{"version": 1, "data": ...}`. When a new Game-Shelf changes a format, it upgrades older files as it starts and first copies them to a `backup` folder beside them. If a file can't be upgraded, nothing is changed and it says why. An older Game-Shelf won't open data saved by a newer one, so it can't damage it.

For developers: all of this is in `datafiles.py`. To change a format, raise the file's number there and add a step that turns the old form into the new one. The settings the page keeps in the browser have their own number in `page.html`, and the window's place has one in `standalone\Main.cs`.

- **If something goes wrong**, `data/log.txt` says what, and `data/log-previous.txt` is from the start before. Neither grows past 1 MB.

## How the code is divided

- **If a store shows an error** after a launcher update, its file format probably changed; launchers can do that without notice. Each store has a file of its own: `store_steam.py`, `store_gog.py`, `store_epic.py` and `store_battlenet.py`.
- **To add a store**, write a file like those and register it in `stores.py`, whose first lines say what the file has to offer. Add it to `FILES` in `standalone/build.py` too. The page, the export and the settings take the store's name and texts from there. What the stores share is in `store_common.py`. Lookups on a store's website, for reviews, giveaways and the wishlist, are separate.
- **Other systems:** everything that talks to Windows is in `windows.py`, which the rest reaches through `system.py`. Support for another system would start with a file offering the same functions.

## Tests

`py -m unittest` runs the unit tests in `tests`, in a few seconds. They cover reading the stores, saved data and its upgrades, categories, save folders, the wishlist, giveaways, who the local server answers, and the filters, grouping and menus of the page. They only use made-up games in a temporary folder: they never read your library, go online or start a game or launcher. GitHub runs them on every upload and before every release. The page's tests are in `tests/page_tests.js` and run in Microsoft Edge, without a window. They don't check how things look, so also try changes to `page.html` in the browser.

## Releasing a version on GitHub

Set `VERSION` in `app.py`, which About and the exe's properties show, and commit and push that. Then push a tag with the same number after a "v":

    git tag v1.0.0
    git push origin v1.0.0

GitHub then checks that the tag and `VERSION` agree, runs the unit tests, builds `Game-Shelf.exe` on its own Windows machine, starts it to check that it works (`standalone\check.py`), and puts it in a draft release with its SHA-256 fingerprint. If anything fails, there's no release. Nobody else sees the draft until you publish it. The steps are in `.github/workflows/release.yml`; "Run workflow" under Actions tries the build and the check without making a release.

## License of the parts

Game-Shelf is under the MIT license, in `LICENSE.txt`. The exe also includes Python and Microsoft's WebView2 files. Their licenses are inside, and "About and licenses" in the settings menu shows them all. Python is unchanged except that tests, developer tools and other parts Game-Shelf doesn't need are left out, and its library is precompiled into one file.
