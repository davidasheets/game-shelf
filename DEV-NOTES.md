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
- **Show once** (under View options, Games in several stores) matches games by title, ignoring small wording differences (™, "&", 2 or II, GOTY, the word "Edition"). Words like Deluxe, Definitive or Remastered still count. Same-named games stay separate when they were released more than five years apart by different makers, or when a year in the title disagrees. A release year taken from Steam for another store's game doesn't count here. A game installed from two stores keeps an entry for each installed copy.
- **Developers and publishers** whose names differ only in capitals or spaces, such as SEGA and Sega, are shown and filtered as one, spelled the way most of your games have it.
- **Bought date** is the day a game was added to your account, so gifts, keys and free games have one too. Steam's comes from its license file, `licensecache`: the earliest date if you got a game more than once, and none for family-share games. GOG and Epic keep a date of their own, and Battle.net has none.
- **Family-share games**: Steam games that are only there because someone in your Steam family shares them are marked "Shared", and their window says by whom. "Family-share games" in View options hides them. With "Show once", Install uses your own copy before a shared one. This comes from Steam's `licensecache` file on your PC; if that can't be read, Game-Shelf warns you once when it is first set up, and newly shared games may show as your own.
- **DLC**: a game's window says how many of its add-ons you own in each store, and opens to list them. Each name is a link that opens in your browser: to the store page for Steam, and to a search for the name on GOG and Epic, whose page addresses aren't kept on your PC. It comes from the stores' own files on your PC. Stores also file things like soundtracks and art books as DLC, and the total can include DLC that is no longer sold.
- **Battle.net** keeps no list of your games, so Game-Shelf works it out from two things on this PC: the licenses and game accounts in Battle.net's log of the last sign-in, and its catalog, which says which game each license is for. A game that is free to play is only listed while it's installed, unless you hold a license for it. So World of Warcraft shows when it's installed or when you own an expansion the catalog names. An older game without a license in the log counts as yours if you have a game account for it, which can also be left from a free test. Games found before stay listed if Battle.net deletes its log or catalog. Battle.net doesn't record time played, purchase dates or DLC. The log also holds your name and account number; Game-Shelf doesn't keep or show those, so it can't tell you when another account is signed in.
- **Custom games**: "Add a custom game" under the gear button is for games that aren't from one of your stores. Choose the program or the folder and Game-Shelf fills in the title, the maker and the size it can work out from the files. The rest is up to you. Covers are looked up by title at Steam, GOG, PCGamingWiki and Wikipedia, and PCGamingWiki also fills in the developer, publisher, release year and genres it knows, while you add or edit a game, or you can use your own picture; the one you choose is saved on this PC. Change or remove it later with Manage in the game's window. Removing it never touches the game's files.
- **Your custom games** are in `data/custom-games.json`, and their covers in `data/covers`.
- **Updates**: when it opens, the page asks GitHub once for the latest release, unless that's turned off in Settings. The request has nothing about the user in it. `updates.py` downloads the exe only after the user agrees, and uses it only if its size and SHA-256 fingerprint are the ones GitHub gives. That catches damaged downloads. The exe itself then checks the signature that comes with it (`standalone\Signed.cs`), so that someone who takes over the GitHub account can't send out an update: it has to be signed with the main or the spare key, for this exact file, with a newer version number. The server ends with code 5, and if the signature is right the window (`Replace` in `standalone\Main.cs`) moves the exe to `Game-Shelf-data\update\previous.exe`, puts the new one in its place and opens it. If that fails the old one goes back, and otherwise it's removed once the new window shows its page. The window shows the notes of the latest release, so write them for users before publishing. In a browser there's only a link to the release. A release needs the exe under the name `Game-Shelf.exe`, and is offered as soon as it's published as the latest.
- **Wrong values in the data files** go back to the usual ones when they're read (`datafiles.fitted`), and the rest is kept. A file that can't be read at all is set aside as `.damaged`, or fetched again if it came from the internet. Only a damaged `categories.json` stops the start, with a message, so that nothing overwrites it. `tests/test_malformed.py` puts wrong values in every file, so a new data file needs a sample there.
- **Settings** (in the settings menu) has how long messages stay, how often to look for installs that were started elsewhere, and when to read the stores' lists again. The choices and their texts are in `settings.py`, the user's in `data/settings.json`. The other times are fixed on purpose. A full read of the stores takes a second or two, so a timed one waits until nobody has clicked, typed or scrolled for 3 seconds and no window or menu is open.
- **Export all games to CSV** (in the settings menu) saves a list for a spreadsheet, with a row for each copy of a game. It includes every game, whatever filters are on, also family-share games and games that are no longer available. A title that begins like a formula, such as "-KLAUS-", gets an apostrophe in front so the spreadsheet treats it as text.

## Views, filters and categories

- **Filters** are the boxes on the left. "+ Add filter" adds one for nearly anything Game-Shelf can show: genre, developer, time played, scores, sizes, dates and more. A game has to match every filter that is on. A number such as "2 (3,008)" is how many games match along with your other filters, then how many there are in all. The boxes you add stay when you close Game-Shelf, and it opens with the filters you had on. Click a filter above the games to turn it off.
- **Manage filters** (in the settings menu) lists every filter, along with the sort, group, column and cover text of the same name. Untick one and it's left out of all those menus, and taken out of the current view. A saved view that does something with it asks whether to turn it back on; if you cancel, you stay in the current view. An empty filter box or a column that isn't showing doesn't count. Your choice is in `data/turned-off.json`.
- **In parentheses** after a name in Manage filters are the stores that have the information, from "gives" in each store's file. Nothing there means it works for every store. After a semicolon come the stores whose games borrow it: Steam's reviews and age ratings for other stores' games (GOG's own age ratings come first), and Steam's publishers, release years and tags for Epic games.
- **The left side can be folded away** with the button at its top, or Ctrl+B. A strip stays, with that button, the settings menu, how many filters are on, and running installs. The browser remembers it, like the width.
- **The width of the left side** changes when you drag the line between it and the games, or with the arrow keys while the line has the focus. Double-click it for the usual width. A wider side shows its choices in columns. The games keep at least 460 pixels. The browser remembers the width, like the cover and text sizes. In a very narrow window the left side is at the top instead, and there's no line.
- **Your saved views** are in `data/views.json`. A view keeps the filters, search, sorting, grouping, columns, cover text and store options.
- **What you were looking at** is in `data/last-view.json`, saved a moment after each change. Game-Shelf opens with it: the filters, sorting, grouping, columns and the saved view that was open. A search is only kept if it's part of that saved view.
- **Favorites** (the hearts) are in `data/favorites.json`. They're separate from categories.
- **My status and My score** are set at the bottom of a game's view, or for several games with Select. The status is Not started, Playing, On hold, Finished or Abandoned, and the score 1 to 10. Both can be a filter, sort, group, column and cover text. They belong to the game, so its copies in all stores share them.
- **Hide this game**, beside them, leaves a game out of the lists and all counts. It stays in your library: tick "Hidden" under "On this PC" to see hidden games, where "Stop hiding" brings them back. While a hidden game matches your filters or search, a button above the games offers to show it. The wishlist and giveaways still know that you own it, and the CSV export includes it, marked as hidden.
- **Hidden games, statuses and scores** are in `data/my-details.json`. Nothing is sent to the stores. "Import from stores" can fill in hidden games and scores from them.
- **Install drive** is the drive of an installed game's folder.
- **Your categories** are saved in `data/categories.json`. They started as a copy of your Steam collections and GOG Galaxy tags; changes here don't go back to the launchers.
- **Manage categories** lists your own categories first, then the ones imported from your stores, with the store beside each. An imported category stays in that section if you rename it.
- **Import from stores** (under Manage categories) adds what is new since the last import. It never removes anything, follows categories you renamed, and doesn't bring back games you took out. A category you deleted does come back, so hide it instead. It also hides the games you hid in Steam or GOG Galaxy, and turns your GOG Galaxy ratings of 1 to 5 stars into scores of 2 to 10. A score you gave here is never replaced, and each game is brought in only once: if you show it again or take its score away here, it stays that way, and later changes in the store aren't followed. This also happens at the very first start.
- **Epic collections:** the Epic launcher deletes its local copy of a collection when you change it, and saves it again when you view it. If an import says one couldn't be read, open it in Epic and import again.
- **Hidden categories** and the import history are in `data/category-info.json`. Back up the whole `data` folder to keep everything.

## Playing, installing and saves

- **Manage**, beside Play in a game's view, has everything else: open it in its store, its game and save folders, a loader, PCGamingWiki and uninstall. GOG Galaxy has no link that starts an uninstall, so "Uninstall in GOG" opens the game's page there. After you press Uninstall, a bar shows how much of the game's folder is gone, and the view closes once the store has removed the game. Installing works the same way: after you press Install, a bar shows how far it is, and the view closes when the game is ready. Every few seconds Game-Shelf also asks each store's file what it's installing (`installing()`), so installs started in the store, or before Game-Shelf was opened, show up by themselves. Stores keep paused and abandoned installs on record too, so one that wasn't asked for here only shows once more of it arrives, and goes away a few minutes after that stops. For Steam it adds up the pieces Steam has finished downloading; for GOG and Epic the bar compares the folder with the full size in the log that store keeps. GOG Galaxy gives every file its full size at the start, so of the files that still end in `.download` only the part that Windows says has been written counts (`bytes_written` in `windows.py`).
- **Battle.net** ignores commands while it's starting. So Game-Shelf opens it, waits up to a minute until its log says someone is signed in, and repeats the command until the log says it was taken. Install opens the game's page in Battle.net and brings its window to the front; right after an uninstall, that page can still say Play until you press it; the bar then follows the log of Battle.net's helper. Uninstall asks first, then runs the uninstaller Windows has on record for that game.
- **Loaders** (a script extender or mod manager that Play starts in place of a game) are in `data/loaders.json`, one per installed copy.
- **Save folders** come from [PCGamingWiki](https://www.pcgamingwiki.com), through the [Ludusavi manifest](https://github.com/mtkennerly/ludusavi-manifest). The full list is downloaded to `data/save-locations.json` and checked for updates weekly. "Refresh PCGamingWiki save information" under "Get online information" downloads it again right away. Lookups happen on this PC, so your game list isn't sent anywhere. The PCGamingWiki button uses the same list to find a game's page, or searches the wiki if the game isn't listed.

## Reviews and sizes

- **Get online information** (in the settings menu) has the four look-ups that fill in what the launchers don't keep. Each says what it sends and downloads, when it was fetched last, and how many games it might fill in; games looked up before without a result are counted apart. They run one after the other on the server, so the window can be closed meanwhile. "Get everything" takes them in the order they need each other: the PCGamingWiki list has Steam numbers for the reviews, and the reviews find the numbers that the age ratings and details use. `online.py` has the order, and each look-up's own file has an `about` with its numbers.
- **Reviews and critic scores** come from Steam's and GOG Galaxy's own files. "Get Steam reviews for other stores' games" under "Get online information" fills in the games you don't own on Steam: it sends Steam their Steam numbers, or their titles where no number is known, and saves the scores in `data/steam-reviews.json`. It only runs when you click it.
- **Features** (such as single-player, online co-op, controller support or VR) and **Tags** can each be a filter, sort, column and cover text, and are in a game's view. Each store has its own words for features, so each store's file turns them into the list in `store_common.py`. Steam's files have both, but its tags only as numbers; `steam_tags.py` has the names. Epic's files have features and no tags beside genres, and a game counts as having cloud saves when its details name a folder for them. GOG's have neither.
- **Last played and last updated**: Epic notes when a game was last started in `last-played.json`, only since a newer version of its launcher, and drops the date when you uninstall the game. For Battle.net, last updated is the time of the `.build.info` file in the game's folder. An install writes it and playing doesn't. That an update writes it too is likely, but hasn't been seen yet.
- **Age rating**: "Get age ratings and missing details" under "Get online information" asks GOG for the public page of each GOG game, and Steam for the ratings of 100 games at a time, by their Steam numbers. For games from other stores that's the number found by "Get Steam reviews for other stores' games", so press that first. The same answer fills in the publisher, release year and tags of Epic games, which Epic doesn't keep on your PC; "fromSteam" in a store's file says which of these it needs. The year is that of Steam's first release date, which can differ from Epic's. No titles are sent. It only runs when you click it, saves the answers in `data/game-info.json`, and asks about a game again after half a year. See `gameinfo.py`.
- **Whose rating it is** is shown with it, because boards judge the same game differently. The American one (ESRB) comes first. Without one, Steam's games get the German one: from the USK, or "Steam" when Steam rated the game itself, which German law requires. The filter and sort use the age.
- **Size** is what a game takes on this PC once it's installed. Before that it's about how much it needs, which a "~" says. It can be a filter, column, cover text, sort or group. To see only what takes up your drives, also filter by "On this PC: Installed". It used to be two things, "Size on disk" and "Install size"; saved views from then are converted, see `one_size` in `datafiles.py`. The CSV export still has both. For games that aren't installed, Steam keeps the size on your PC. For GOG, press "Get install sizes for GOG games" under "Get online information", which downloads a small public file per game from GOG and saves the sizes in `data/install-sizes.json`. Pressing it again only fetches games with a new version, or where the add-ons you own have changed. GOG sizes include every add-on you own, so installing without some of them takes less. Epic only writes a size in its log once you point at the game in its launcher, so Game-Shelf picks those up as you browse there. Neither an install size nor a critic score is taken over from a copy in another store, except by "Show once", which makes one entry of the copies.
- **Folder sizes** of installed games are in `data/folder-sizes.json`, because GOG and Epic don't record them. Game-Shelf measures the folders again in the background each time it starts.

## Wishlist and giveaways

- **Bring in from stores** (on the Wishlist page) adds the wishlists kept at Steam and GOG, see `wishlists.py`. No launcher keeps them on this PC, so this asks each store's public address, with the Steam account number or GOG user name found on this PC, and only when the button is pressed. It works only while the privacy settings there let everyone see the wishlist. Epic has no such address. A game that's on both lists is shown once. What you take off a store's wishlist goes here too the next time, unless it has a price to wait for, and what you take off here isn't brought in again. CheapShark isn't asked anything until you check a price, and "Check all" looks up new games by their Steam numbers in CheapShark's list of deals, 60 in a request and at most 300 each time. That list covers Steam's own shop, so a game that's only sold elsewhere now isn't found. "Check deals" on the game looks in all shops.
- **GOG's own prices** (`gogshop.py`): games from the GOG wishlist get GOG's price from GOG itself, 50 games a request, when they're brought in and at each "Check all". Only the games' numbers are sent. Once CheapShark has deals for a game, those are shown instead. "Check all" asks CheapShark only about games with a Steam number; for others, press "Check deals" on the game. The Steam number of a GOG game comes from the PCGamingWiki list on this PC, and only when the name is the same, because the list puts add-ons under their base game.
- **Preferred store**: marked under "Stores and accounts", and saved as `preferredStore` in settings.json. It decides which copy Install uses when you own a game in several stores, where the store buttons of the wishlist and giveaways go, and which store's price the wishlist shows. Up to 1.2.0 this was "Install from", saved in each view, and a separate "Default store"; the first start takes over "Install from".
- **Sorting the wishlist**: click a column heading (name, original price, discount price, discount %, lowest store, price at your preferred store, price from (GOG itself or CheapShark), last checked), and again to turn the order around. The Sort menu has those too, and price reached first, closest to my price, closest to its lowest ever, newest on the list and already owned first. Games without the value come last. The Columns menu turns columns off. When those left don't fit, the pictures go first, and then the page scrolls sideways like the game list, with the headings above their columns (`fitWish`).
- **Already owned**: the Wishlist page warns at its top about games you own in any store, and "Already owned first" sorts them there. Games someone shares with you don't count.
- **Wishlist**: its own page, beside My games. Search for a game to add it, set the price you want to pay, and press "Check deals" or "Check all". Prices come from [CheapShark](https://www.cheapshark.com), in US dollars, and cover Steam, GOG, Epic and other shops. A popup says when a price is reached, and again only if it rises and drops once more. "Check prices once a day while Game-Shelf is open" is off unless you turn it on. CheapShark sees the titles you search for and the games you check, never your library. "Open on Steam" (or GOG or Epic, whichever is your preferred store) opens the game there, by a search for its title when its exact page isn't known. "Open deal" goes through CheapShark's own link, which is their condition for using the prices. The small pictures come from the shops' picture servers.
- **Your wishlist** is in `data/wishlist.json`, with the prices found last.
- **Giveaways**: its own page, listing games you can claim for free now from Epic, Steam and GOG, with "Other shops" below. "Claim", or the game's picture, opens the shop's site, where you sign in and claim it yourself. The game then shows as yours once that store's launcher has noticed, which for Epic can take 40 minutes unless you click on the launcher's window. "Open on Steam" (or GOG or Epic, whichever is your preferred store) shows the game there, by a search for its title when its exact page isn't known. The number beside Giveaways is how many you can still claim, and a green label such as "2 new" beside it counts those that came since you last opened the page. One that hasn't started says when it does in place of its buttons, and counts as new from the moment it starts. A message names new ones when they can be claimed, and while the left panel is folded away its button has a green dot. It looks once a day while Game-Shelf is open, and again when an Epic giveaway starts or ends; a box at the bottom of the page turns that off. The lists come from Epic, Steam and [GamerPower](https://www.gamerpower.com), and nothing about you or your games is sent to them. Epic's list is one its store uses rather than an official service, so it could change. Amazon Luna has a button to its page, because Game-Shelf can't read its list, and says when you last pressed it (green after a week, `lunaAt` in giveaways.json). That never counts in the number or the label beside Giveaways.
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

`py -m unittest` runs the unit tests in `tests`, in a few seconds. They cover reading the stores, saved data and its upgrades, categories, hidden games, statuses and scores, save folders, the wishlist, giveaways, who the local server answers, and the filters, grouping and menus of the page. They only use made-up games in a temporary folder: they never read your library, go online or start a game or launcher. GitHub runs them on every upload and before every release. The page's tests are in `tests/page_tests.js` and run in Microsoft Edge, without a window. They don't check how things look, so also try changes to `page.html` in the browser.

## Releasing a version on GitHub

Set `VERSION` in `app.py`, which About and the exe's properties show, and commit and push that. Then push a tag with the same number after a "v":

    git tag v1.0.0
    git push origin v1.0.0

GitHub then checks that the tag and `VERSION` agree, runs the unit tests, builds `Game-Shelf.exe` on its own Windows machine, starts it to check that it works (`standalone\check.py`, which does so on a desktop of its own that's never shown; add `--show` to see its windows), and puts it in a draft release with its SHA-256 fingerprint. If anything fails, there's no release. Nobody else sees the draft until you publish it. The steps are in `.github/workflows/release.yml`; "Run workflow" under Actions tries the build and the check without making a release.

**Sign it before you publish it.** Download `Game-Shelf.exe` and `Game-Shelf.exe.sha256` from the draft into one folder, then sign with the main key:

    py standalone\signing.py sign "<folder>\Game-Shelf.exe" "<your keys>\game-shelf-main.key"

It shows the version and fingerprint to compare with the draft, asks for the passphrase, and writes `Game-Shelf.exe.sig` beside the exe. Add that file to the draft and publish. Without it nobody's copy installs the update, and people are told it has no signature.

**The keys** are two RSA pairs of 3072 bits, made once, before the first release that can update itself:

    py standalone\signing.py make-key main "<a folder of your own>"
    py standalone\signing.py make-key spare "<a USB stick>"

The public halves go in `standalone\keys`: commit those, as they're built into the exe, which accepts either key. The private ones never go in this folder, on GitHub or in a chat. Keep a copy of the main one somewhere safe, and the spare one offline. If the main one is lost, sign with the spare. If one is stolen, delete its public half, make a new key in its place, and sign that release with the other. If both are lost, everyone has to download the next version by hand.

## License of the parts

Game-Shelf is under the MIT license, in `LICENSE.txt`. The exe also includes Python and Microsoft's WebView2 files. Their licenses are inside, and "About and licenses" in the settings menu shows them all. Python is unchanged except that tests, developer tools and other parts Game-Shelf doesn't need are left out, and its library is precompiled into one file.
