# Game-Shelf

One local page for your Steam, GOG and Epic games. Needs 64-bit Windows 10 or 11. `Game-Shelf.exe` brings its own Python; running it from the code needs Python 3.

This folder is the code. To use Game-Shelf, install it from here to a folder of its own.

## Install

Double-click `Install.bat` and type the folder you want, such as `D:\Games\Game-Shelf`. It builds the program and puts `Game-Shelf.exe` there; open that to start. Your games data is kept beside it in `Game-Shelf-data`. Building needs Python 3 and 64-bit Windows, and internet the first time, to download Microsoft's WebView2 files from NuGet; their fingerprints are checked. Using the result doesn't need Python.

- **To update** after changing the code, close Game-Shelf and run `Install.bat` again. It remembers the folder, and only replaces the exe.
- **Data from before:** if this folder still has `standalone\Game-Shelf-data`, the first install offers to move it. It copies the data, compares every file, and only then removes the original.
- **From a command line:** `py install.py "D:\Games\Game-Shelf"`. Add `--move` or `--keep` to answer the question about the data beforehand.

## Run it from the code

This is for trying out changes. It opens in your browser and keeps separate data in `data`. Where this page mentions `data` below, the installed program uses its `Game-Shelf-data` folder.

**Start:** double-click `Start Game-Shelf.bat`. It stops by itself about five minutes after you close the page.

**Stop now:** double-click `Stop Game-Shelf.bat`.

- **Where the data comes from:** files the Steam, GOG Galaxy and Epic launchers keep on this PC. They are only read, never changed. No passwords or API keys are used.
- **The page is private to you:** it only answers on this PC, and its address ends in a secret key, so other people and programs on the PC can't simply ask for it. The key is kept in `%LOCALAPPDATA%\Game-Shelf\key.txt`. If you bookmark the page, bookmark the address with the key. Delete that file while Game-Shelf is closed to get a new one.
- **Other sites** are only contacted over https, and never followed to an address without it.
- **New purchases** appear once that store's launcher has been opened and has updated its own list. Then press Refresh.
- **Your categories** are saved in `data/categories.json`. They started as a copy of your Steam collections and GOG Galaxy tags; changes here don't go back to the launchers.
- **Manage categories** lists your own categories first, then the ones imported from your stores, with the store beside each. An imported category stays in that section if you rename it.
- **Import from stores** (under Manage categories) adds what is new since the last import. It never removes anything, follows categories you renamed, and doesn't bring back games you took out. A category you deleted does come back, so hide it instead.
- **Epic collections:** the Epic launcher deletes its local copy of a collection when you change it, and saves it again when you view it. If an import says one couldn't be read, open it in Epic and import again.
- **Hidden categories** and the import history are in `data/category-info.json`. Back up the whole `data` folder to keep everything.
- **Your saved views** are in `data/views.json`. A view keeps the filters, search, sorting, grouping, columns, cover text and store options.
- **Export all games to CSV** (in the settings menu) saves a list for a spreadsheet, with a row for each copy of a game. It includes every game, whatever filters are on, also family-share games and games that are no longer available. Install sizes that are only an estimate from another store are left out. A title that begins like a formula, such as "-KLAUS-", gets an apostrophe in front so the spreadsheet treats it as text.
- **What you were looking at** is in `data/last-view.json`, saved a moment after each change. Game-Shelf opens with it: the filters, sorting, grouping, columns and the saved view that was open. A search is only kept if it's part of that saved view.
- **If something goes wrong**, `data/log.txt` says what, and `data/log-previous.txt` is from the start before. Neither grows past 1 MB.
- **Folder sizes** of installed games are in `data/folder-sizes.json`, because GOG and Epic don't record them. Game-Shelf measures the folders again in the background each time it starts.
- **Your custom games** are in `data/custom-games.json`, and their covers in `data/covers`.
- **Your wishlist** is in `data/wishlist.json`, with the prices found last.
- **Giveaways** found last, and the ones you hid, are in `data/giveaways.json`.
- **Show once** (under View options, Games in several stores) matches games by title, ignoring small wording differences (™, "&", 2 or II, GOTY, the word "Edition"). Words like Deluxe, Definitive or Remastered still count. Same-named games stay separate when they were released more than five years apart by different makers, or when a year in the title disagrees. A game installed from two stores keeps an entry for each installed copy.
- **Games a store no longer lists** stay on the shelf, greyed out and marked NOT AVAILABLE. Game-Shelf remembers every game it has seen in `data/library.json`. Open one to remove it for good.
- **If a launcher isn't on this PC,** the other stores work as usual. If it was here before, Game-Shelf keeps its last known list and says so. To clear that list, open "Stores and accounts" in the settings menu.
- **Developers and publishers** whose names differ only in capitals or spaces, such as SEGA and Sega, are shown and filtered as one, spelled the way most of your games have it.
- **Favorites** (the hearts) are in `data/favorites.json`. They're separate from categories.
- **Manage**, beside Play in a game's view, has everything else: open it in its store, its game and save folders, a loader, PCGamingWiki and uninstall. GOG Galaxy has no link that starts an uninstall, so "Uninstall in GOG" opens the game's page there. After you press Uninstall, a bar shows how much of the game's folder is gone, and the view closes once the store has removed the game. Installing works the same way: after you press Install (or start it in the store with the game open here), a bar shows how far it is, and the view closes when the game is ready. For Steam it adds up the pieces Steam has finished downloading; for GOG and Epic the bar compares the folder with the full size in the log that store keeps.
- **Loaders** (a script extender or mod manager that Play starts in place of a game) are in `data/loaders.json`, one per installed copy.
- **Reviews and critic scores** come from Steam's and GOG Galaxy's own files. "Get Steam reviews for GOG and Epic games" in the settings menu fills in the games you don't own on Steam: it sends Steam their Steam numbers, or their titles where no number is known, and saves the scores in `data/steam-reviews.json`. It only runs when you click it.
- **Install size** shows how much room a game needs, as a column, cover text, sort or group; installed games show what they really take. Steam keeps this on your PC. For GOG, press "Get install sizes for GOG games" in the settings menu, which downloads a small public file per game from GOG and saves the sizes in `data/install-sizes.json`. Pressing it again only fetches games with a new version, or where the add-ons you own have changed. GOG sizes include every add-on you own, so installing without some of them takes less. Epic only writes a size in its log once you point at the game in its launcher, so Game-Shelf picks those up as you browse there. A "~" means the store gave no size, so it is taken from another copy of the same game, usually in another store.
- **Filters** are the boxes on the left. "+ Add filter" adds one for nearly anything Game-Shelf can show: genre, developer, time played, scores, sizes, dates and more. A game has to match every filter that is on. A number such as "2 (3,008)" is how many games match along with your other filters, then how many there are in all. The boxes you add stay when you close Game-Shelf, but it always opens with every filter off. Click a filter above the games to turn it off.
- **Custom games**: "Add a custom game" under the gear button is for games that aren't from Steam, GOG or Epic. Choose the program or the folder and Game-Shelf fills in the title, the maker and the size it can work out from the files. The rest is up to you. Covers are looked up by title at Steam, GOG, PCGamingWiki and Wikipedia, and PCGamingWiki also fills in the developer, publisher, release year and genres it knows, while you add or edit a game, or you can use your own picture; the one you choose is saved on this PC. Change or remove it later with Manage in the game's window. Removing it never touches the game's files.
- **Wishlist**: its own page, beside My games. Search for a game to add it, set the price you want to pay, and press "Check deals" or "Check all". Prices come from [CheapShark](https://www.cheapshark.com), in US dollars, and cover Steam, GOG, Epic and other shops. A popup says when a price is reached, and again only if it rises and drops once more. "Check prices once a day while Game-Shelf is open" is off unless you turn it on. CheapShark sees the titles you search for and the games you check, never your library. "Open on Steam" (or GOG or Epic: choose with "Default store" at the top) opens the game there, by a search for its title when its exact page isn't known. "Open deal" goes through CheapShark's own link, which is their condition for using the prices. The small pictures come from the shops' picture servers.
- **Giveaways**: its own page, listing games you can claim for free now from Epic, Steam and GOG, with "Other shops" below. "Claim" opens the shop's site, where you sign in and claim it yourself. The game then shows as yours once that store's launcher has noticed, which for Epic can take 40 minutes unless you click on the launcher's window. "Open on Steam" (or GOG or Epic, the same default store as the wishlist) shows the game there, by a search for its title when its exact page isn't known. The number beside Giveaways is how many you can still claim, and a dot means some are new. It looks once a day while Game-Shelf is open, and again when an Epic giveaway starts or ends; a box at the bottom of the page turns that off. The lists come from Epic, Steam and [GamerPower](https://www.gamerpower.com), and nothing about you or your games is sent to them. Epic's list is one its store uses rather than an official service, so it could change. Amazon Luna has only a button to its page, because Game-Shelf can't read its list.
- **DLC**: a game's window says how many of its add-ons you own in each store, and opens to list them. Each name is a link that opens in your browser: to the store page for Steam, and to a search for the name on GOG and Epic, whose page addresses aren't kept on your PC. It comes from the stores' own files on your PC. Stores also file things like soundtracks and art books as DLC, and the total can include DLC that is no longer sold.
- **Family-share games**: Steam games that are only there because someone in your Steam family shares them are marked "Shared", and their window says by whom. "Family-share games" in View options hides them. With "Show once", Install uses your own copy before a shared one. This comes from Steam's `licensecache` file on your PC; if that can't be read, Game-Shelf warns you once when it is first set up, and newly shared games may show as your own.
- **Accounts** aren't kept here. Game-Shelf reads what each launcher saved for the account signed in last. "Stores and accounts" in the settings menu shows which account that is, opens the launcher so you can switch, and lets you point to a launcher's folder if it isn't found by itself. That choice is saved in `data/store-settings.json`.
- **Save folders** come from [PCGamingWiki](https://www.pcgamingwiki.com), through the [Ludusavi manifest](https://github.com/mtkennerly/ludusavi-manifest). The full list is downloaded to `data/save-locations.json` and checked for updates weekly. "Refresh PCGamingWiki save information" in the settings menu downloads it again right away. Lookups happen on this PC, so your game list isn't sent anywhere. The PCGamingWiki button uses the same list to find a game's page, or searches the wiki if the game isn't listed.
- **If a store shows an error** after a launcher update, its file format probably changed. The code for each store is in `stores.py`.
- **Other systems:** everything that talks to Windows is in `windows.py`, which the rest reaches through `system.py`. Support for another system would start with a file offering the same functions.

## Sharing it

`Game-Shelf.exe` is all anyone else needs. It starts with no data, then imports from whichever of Steam, GOG Galaxy and Epic it finds on their PC. Never share the `data` or `Game-Shelf-data` folder: they hold your own library, wishlist and store account numbers. Git is set to skip them.

## One file with its own window

`standalone\Game-Shelf.exe` is the whole app in one file. Open it and Game-Shelf appears in its own window; closing the window stops it. It keeps everything in a `Game-Shelf-data` folder beside the exe, so move the two together. To update, replace the exe, or run `Install.bat` again. The exe itself never contains your data; the folder does. It's separate from the copy started with `Start Game-Shelf.bat`: changes in one don't show up in the other.

It needs 64-bit Windows 10 or 11. The window uses Microsoft's WebView2, which is part of Windows 11; without it, Game-Shelf opens in your browser. Rebuild it with `py standalone\build.py`, which uses the C# compiler that comes with Windows.

## Updates and saved data

Every data file starts with the version of its format, such as `{"version": 1, "data": ...}`. When a new Game-Shelf changes a format, it upgrades older files as it starts and first copies them to a `backup` folder beside them. If a file can't be upgraded, nothing is changed and it says why. An older Game-Shelf won't open data saved by a newer one, so it can't damage it.

For developers: all of this is in `datafiles.py`. To change a format, raise the file's number there and add a step that turns the old form into the new one. The settings the page keeps in the browser have their own number in `page.html`, and the window's place has one in `standalone\Main.cs`.

## Tests

`py -m unittest` runs the unit tests in `tests`, in a few seconds. They cover reading the stores, saved data and its upgrades, categories, save folders, the wishlist, giveaways, who the local server answers, and the filters, grouping and menus of the page. They only use made-up games in a temporary folder: they never read your library, go online or start a game or launcher. GitHub runs them on every upload and before every release. The page's tests are in `tests/page_tests.js` and run in Microsoft Edge, without a window. They don't check how things look, so also try changes to `page.html` in the browser.

## Releasing a version on GitHub

Set `VERSION` in `app.py`, which About and the exe's properties show, and commit and push that. Then push a tag with the same number after a "v":

    git tag v1.0.0
    git push origin v1.0.0

GitHub then checks that the tag and `VERSION` agree, runs the unit tests, builds `Game-Shelf.exe` on its own Windows machine, starts it to check that it works (`standalone\check.py`), and puts it in a draft release with its SHA-256 fingerprint. If anything fails, there's no release. Nobody else sees the draft until you publish it. The steps are in `.github/workflows/release.yml`; "Run workflow" under Actions tries the build and the check without making a release.

## Not affiliated

Game-Shelf isn't made or endorsed by Valve, GOG, Epic Games, Amazon, Microsoft, PCGamingWiki, CheapShark or GamerPower. Their names and all cover art belong to their owners. It reads files the launchers keep on your own PC, and those can change without notice.

## License

Game-Shelf is under the MIT license, in `LICENSE.txt`. The exe also includes Python and Microsoft's WebView2 files. Their licenses are inside, and "About and licenses" in the settings menu shows them all. Python is unchanged except that tests, developer tools and other parts Game-Shelf doesn't need are left out, and its library is precompiled into one file.
