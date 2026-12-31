# WeChat

To look up a message, choose a chat file you exported. For scheduled updates, Home search or First Dream, this Mac also needs a separately configured and authorized read-only tool. The copy it saves after a successful sync is called a snapshot.

## What to do

1. In Finder, locate the official `Oddot-WeChat.zip` supplied for your version of Oddot. Keep the original ZIP. If your browser extracted it, retrieve the original download. Compressing the folder again changes the file that Oddot checks.

2. In Oddot, choose Connectors → Import in the sidebar and click Choose file. Select the original ZIP and click Preview at the bottom right of the file dialog. Check the name and access shown, then click Import. The WeChat details open automatically. If you can already see this guide, start at the next step.

3. On the WeChat card in Oddot, turn on Use in Oddot at the top right. Search chats and Connect WeChat will appear below. If you’ve synced before, the button says Sync now. To come back later, open Import → Imported → WeChat.

4. In Oddot, click Search chats → Choose archive. Select an authorized ChatLab JSON/JSONL, WeFlow JSON, WeChat TXT or ZIP export. Enter part of a message and click Search. To try a sample, extract a copy of the ZIP in Finder and select `example.chatlab.json`. Copy a short phrase from the first message into Search to find one example. For file searches, you’re all set.

5. In Oddot, if a local reader is already configured, open Search chats → Snapshot. Click Use snapshot first if a file is selected. Check the last sync time and search for a familiar message. If you have yet to create a snapshot, continue to step 6.

6. On the WeChat card in Oddot, click Connect WeChat or Sync now. Review the scope and click Sync. When it finishes, check that Last successful sync shows the time of this attempt. Check the chat and message counts too. For access errors, follow Permissions below.

7. In Oddot, for regular updates, choose Scheduled under Sync mode and check the interval, for example every 20 minutes. Version 0.994 may start in On demand mode. Keep Oddot running for scheduled updates.

8. On the WeChat card in Oddot, review what the snapshot includes before turning on Include in Dreaming and Home search. This allows the selected model to read text from direct and group chats in the snapshot. For personal searches only, leave the switch off.

9. On Oddot Home, if you’re preparing your first review, click First Dream. Check that WeChat appears in Review your sources, then click Confirm sources and Start First Dream. If First Dream has already finished, future reviews use the permissions currently in effect.

## Permissions

1. In the Mac file picker, select the archive you want to search. If prompted, check that Oddot is requesting access and click Allow. For text-only search, Oddot needs access only to the selected file.

2. In Oddot, if the local reader is unavailable or its authorization has expired, ask the person who set it up to check the installation and authorization. The ZIP supplies the connector and its guides. The reader is set up separately. You can still search a file using step 4.

3. In Finder, if you see `permission_denied` or a local file access error, identify the app that needs access. Control-click the running Oddot icon in the Dock and choose Options → Show in Finder. Note its location. If the message specifically names the Oddot WeChat helper, check the helper’s location and permissions instead.

4. In System Settings, open Privacy & Security → Full Disk Access. This permits access to protected files, so grant it only to the trusted app that reads the data. Even if an app with the same name is enabled, check that it’s the copy in use. Click +, choose the app you located in step 3 and click Open. Authenticate when prompted and enable its switch.

5. In Oddot, save your drafts. Follow the Mac prompt to quit and reopen the app. Return to the WeChat card and click Connect WeChat or Sync now. If access still fails, note the time and error for the person who set up the reader. Keep chat files, passwords and verification codes private.

## Access and limits

Archive search accepts ChatLab JSON/JSONL, WeFlow JSON, WeChat TXT and ZIP files containing one transcript and its media. Use up to 32 MiB of UTF-8 text and a ZIP up to 64 MiB. Each search returns up to ten matches. Queries and results stay in the local search window. Choose the file again after closing it. A successful archive search verifies the file only. Connection status, scheduled sync and First Dream all depend on a local snapshot.

Scheduled sync updates the snapshot. Memory reviews follow their own schedule and check for changes. To see when you sent messages, enable Include in Dreaming and Home search. Open Review → Activity by hour → Sources, select WeChat sent in Review sources and click Done. The chart counts messages sent and received in selected chats.

## Multimodal processing and local cache

Multimodal is off by default. Text sync and search work without packs. In the WeChat panel, choose Enable multimodal to check four local packs under Connectors → Media (Media processing). These are Text recognition (OCR), Video frames, Transcription and Rich messages & files. If any are missing, click Start download to open Media and download them. Multimodal turns on when all four are ready. Choose Disable multimodal for text only.

For an export directory, use Choose archive to select the JSONL file inside it. Keep the relative paths in the records and the corresponding `media/`, `images/`, `voice/` or `video/` folders beside the JSONL file. With multimodal on, make sure you have permission to read those attachments too. Existing text and message types remain searchable when an attachment is missing, too large or unreadable.

Your Mac processes one item at a time. Media shows a live pending count per pack. Oddot keeps a persistent cache of redacted converted text and by default stores no original images, audio or video. Results from authorized snapshots are added in batches as new records for search and Dreaming, subject to your permissions. Searching an archive does not grant access for Dreaming.

Turning off Use in Oddot leaves the connection in place under In use with the switch off. There is no separate Connected tab.

## Verification

In Oddot, open Search chats → Snapshot. Search for a text message you know arrived after the previous sync and compare its date and content. If only older messages appear, check Last successful sync and try Refresh first. For scheduled sync, wait a full interval and check the time again.

In Oddot, turn off Use in Oddot to pause updates. When resuming, turn on Include in Dreaming and Home search again if you want reviews to use the snapshot. Click Remove connector and confirm to remove the local package. Original exports, existing snapshots, separate permissions and previously created memories remain in place.
