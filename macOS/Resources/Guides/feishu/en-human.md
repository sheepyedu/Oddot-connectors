# Feishu

Choose Feishu direct and group chats to review decisions and follow-ups. Built-in browser OAuth renews tokens automatically out of the box.

## What to do

1. On the Feishu Open Platform, sign in to the developer console with your work account and open or create an enterprise custom app. Request the permissions below and publish a version.

2. In the app’s Security Settings → Redirect URLs, add `http://127.0.0.1:56330/feishu/callback` and save.

3. On the app’s Credentials & Basic Info page, copy the App ID beginning with `cli_` and the App Secret.

4. In Oddot, open Connectors → Feishu → Set up. Under Browser OAuth (recommended), paste the App ID and App Secret.

5. In Oddot, click Authorize in browser and approve the permissions on Feishu. Credentials are saved in Keychain and renewed automatically.

![Enter the app ID and authorize](../../GuideImages/feishu/authorize.png)

6. In Oddot, click Load choices, verify your account and organization, search for groups or people and select conversations.

![Select Feishu chats](../../GuideImages/feishu/chats.png)

7. In Oddot, click Save & sync. Check the numbers added and removed, then click Confirm. When you change the selection later, keep all the items you still want checked. Oddot may clear local copies of excluded items.

## Permissions

1. On the app’s Permissions page, choose user identity and enable `im:chat:read`, `im:message:readonly`, `im:message.p2p_msg:get_as_user`, `im:message.group_msg:get_as_user`, `im:chat.members:read`, `contact:user.base:readonly` and `offline_access` (for auto-renewal).

2. On the Feishu version and release page, create a version, include your account in its availability range and submit it for release.

## Access and limits

Only selected chats visible to this account are synced. Multimodal is off by default. Text, cards and forwarded quotes sync without any media packs. If browser access is revoked, authorize again. Temporary tokens and existing CLI logins are also supported.

To process attachments and embedded images in rich-text messages (`post`), choose Enable multimodal in the Feishu panel. Oddot checks four local packs under Connectors → Media (Media processing). These are Text recognition (OCR), Video frames, Transcription and Rich messages & files. If any are missing, click Start download to open Media and download them. Processing starts automatically when all four are ready. Choose Disable multimodal to return to text-only sync.

Your Mac processes one item at a time. Media shows a live pending count for each pack. By default, Oddot saves only redacted extracted text and keeps no original images, audio or video in app storage. Completed results are added in batches as new records for search and Dreaming, subject to your permissions. Existing captions remain available for oversized or unreadable files.

Turning off Use in Oddot leaves the connection in place under In use with its switch off. Turn it back on there to resume. There is no separate Connected tab.

## Verification

In Oddot, click Done to return to the list and reopen the source. Its Last successful sync should now show the time of your test.

In Oddot, if OAuth fails, confirm `http://127.0.0.1:56330/feishu/callback` and `offline_access` are configured in Feishu. Check release status for missing chats.

Choose this source in Review to count sent and received messages by hour. The activity chart contains counts only.

In Oddot, scheduled sync defaults to every 20 minutes. Click the interval on the card to change it, or choose On demand to refresh manually. Existing settings are kept.
