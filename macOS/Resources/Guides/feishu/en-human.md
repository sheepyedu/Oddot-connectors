# Feishu

Connect direct and group chats. New accounts use Feishu CLI by default, without terminal commands or copying secrets.

## What to do

1. In Oddot, open Connectors → Feishu → Set up and choose Feishu CLI. Existing browser connections keep working.

2. In Oddot, click Install and connect Feishu. If installed, choose the local profile and continue. Oddot verifies the official download and keeps it in its own data folder.

3. In the Feishu browser window, if prompted, create the CLI app, sign in and confirm access. An existing login may skip this step. If the link expires, reconnect from Oddot.

4. In Oddot, confirm the account and wait for chats to load. To switch an existing connection, use the original app and user. Add a separate account for any other identity.

5. In Oddot, only for manual Browser OAuth, create a custom Feishu app, register `http://127.0.0.1:56330/feishu/callback`, supply its App ID and App Secret, then click Authorize in browser.

![Optional manual browser setup](../../GuideImages/feishu/authorize.png)

6. In Oddot, search by chat or contact, select conversations, confirm the account and organization and remove unavailable chats.

![Select Feishu chats](../../GuideImages/feishu/chats.png)

7. In Oddot, click Save & sync. Check the numbers added and removed, then click Confirm. When you change the selection later, keep all the items you still want checked. Oddot may clear local copies of excluded items.

## Permissions

1. On the app’s Permissions page, choose user identity and enable `im:chat:read`, `im:message:readonly`, `im:message.p2p_msg:get_as_user`, `im:message.group_msg:get_as_user`, `im:chat.members:read`, `contact:user.base:readonly` and `offline_access` (for auto-renewal).

2. On the Feishu version and release page, create a version, include your account in its availability range and submit it for release.

## Access and limits

Only selected chats visible to this account are synced. Multimodal is off by default. Text, cards and forwarded quotes sync without any media packs. If browser access is revoked, authorize again. Temporary tokens and existing CLI logins are also supported.

To process attachments and embedded images in rich-text messages (`post`), choose Enable multimodal in the Feishu panel. You may enable only ready packs. Explicitly enable additional packs after installing them. Oddot checks four local packs under Connectors → Media (Media processing). These are Text recognition (OCR), Video frames, Transcription and Rich messages & files. If any are missing, click Start download to open Media and download them. Processing starts automatically when all four are ready. Choose Disable multimodal to return to text-only sync.

Your Mac processes one item at a time. Media shows a live pending count for each pack. By default, Oddot saves only redacted extracted text and keeps no original images, audio or video in app storage. Completed results are added in batches as new records for search and Dreaming, subject to your permissions. Existing captions remain available for oversized or unreadable files.

Turning off Use in Oddot leaves the connection in place under In use with its switch off. Turn it back on there to resume. There is no separate Connected tab.

## Verification

In Oddot, click Done to return to the list and reopen the source. Its Last successful sync should now show the time of your test.

In Oddot, reconnect if sign-in expired. Organization restrictions may require approval. For Browser OAuth check the callback and `offline_access`. Review denied or skipped attachments under Media Processing. Disconnecting unlinks Oddot without signing other tools out.

Choose this source in Review to count sent and received messages by hour. The activity chart contains counts only.

In Oddot, scheduled sync defaults to every 20 minutes. Click the interval on the card to change it, or choose On demand to refresh manually. Existing settings are kept.
