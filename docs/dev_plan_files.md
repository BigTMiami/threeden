# 3den: Files (Cycle 15)

Status: **built through 15.7 (Dec 8, 2026), in version 0.15.0; waiting
for you to try it (step 15.8).** Moved here from [dev_plan_3.md](dev_plan_3.md) on Dec 8, because
Files needs more background than the other cycles: where files are kept,
how they get there, and a new piece of AWS. Step numbers stay 15.x.

Background:
- [architecture.md](architecture.md) §9, "Files and media". This document
  now holds the full picture; §9 points here.
- The prototype's Vault module (`prototype/js/modules/vault/`), for how
  Files behaves today.

**Who does each step:** 🧑 **You** and 🤖 **Claude**, as in dev_plan_3.md.
Claude asks before creating, changing or deleting anything in AWS. File
paths are relative to `prod/` unless they say otherwise. Progress: change ⬜
to ✅.

---

## What Cycle 15 does

The prototype keeps files in the browser, up to 1 MB each. Cycle 15 keeps
them in Amazon S3 instead, so they're shared with the whole group and can
be up to 25 MB.

**Done when:** Maya uploads the lease (a PDF) and a photo of the porch into
a "House" folder in Juniper's Files. Leo opens both from his phone, and
uploads a photo from his camera roll.

**In this cycle:**

- Folders: make, rename, move, and delete (with what's inside).
- Files: upload, open, download, rename, move and delete.
- Photos show as pictures. Other files open in the browser or in the
  phone's viewer.
- Search by name, and list or grid view.
- Limits: 25 MB a file, 1 GB a group, checked on the server.
- Who can do what: `createInVault` to add, `moderate` to delete other
  people's files.
- The cover picture upload that Cycle 12 left out.
- iPhone app: browse, open, and upload from Photos or the Files app.
- A private S3 bucket for the testing server, and an S3 stand-in on the
  Mac.

**Next plan:** documents and notes in Files, comments on files, sharing one
file with chosen people, publishing, the "File from Files" module, PDF
previews, versions, a trash, small preview pictures made by the server,
and photos in Board posts and chat.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **15.1** Design note (below) | 🤖 Claude | Note written |
| ✅ | **15.2** Read the note; OK the bucket, SeaweedFS and boto3 | 🧑 You | Approved (Dec 8) |
| ✅ | **15.3** Make the bucket and its key: run `files_setup.sh` ("Making the bucket," below) | 🧑 You | `./files_setup.sh testing --check` says "Nothing missing." |
| ✅ | **15.4** The S3 stand-in (SeaweedFS) in `compose.yaml` and Caddy | 🤖 Claude | An upload works on the Mac |
| ✅ | **15.5** Server: folders, files, links, limits, and permission tests | 🤖 Claude | `make test` passes |
| ✅ | **15.6** Website: the Files module and full page; the cover picture | 🤖 Claude | A browser check: upload, open, move, delete |
| ✅ | **15.7** iPhone app: Files, with upload from Photos and Files | 🤖 Claude | Builds; tests pass |
| ⬜ | **15.8** Try it, on the Mac and on the testing server | 🧑 You | Works |
| ⬜ | **15.9** Review and commit | 🧑 You | Committed; CI green |

---

## How it fits together

### The pieces

```mermaid
flowchart LR
  subgraph Phone["Browser or iPhone app"]
    C["3den"]
  end
  subgraph Server["Our server (EC2)"]
    API["API<br/>checks permission and limits,<br/>signs links"]
    WK["Worker<br/>deletes removed files<br/>and unfinished uploads"]
    DB[("Postgres<br/>names, folders, sizes")]
  end
  S3[("S3 bucket<br/>the files themselves")]

  C -->|"1. may I upload?"| API
  API -->|"2. a link, good for 15 minutes"| C
  C -->|"3. the file, straight to S3"| S3
  C -->|"4. done"| API
  API --> DB
  API -->|"checks the file arrived"| S3
  WK -->|"deletes"| S3
```

The file itself never passes through our server. The server only decides
who may upload or open what, and signs short-lived links that let the
browser or phone talk to S3 directly. This keeps the server small: a
25 MB upload doesn't tie it up.

### Uploading, step by step

```mermaid
sequenceDiagram
  participant M as Maya's browser
  participant A as API
  participant S as S3
  M->>A: I'd like to upload lease.pdf, 2.1 MB, into House
  A->>A: May she add files? Under 25 MB? Group under 1 GB?
  A->>M: Recorded as "uploading". Here's a link (15 minutes, this file, at most 2.1 MB)
  M->>S: lease.pdf
  S->>M: OK
  M->>A: Done
  A->>S: Is it there, and the right size?
  A->>M: Ready. Everyone in Juniper can see it now.
```

- **Until step 4,** nobody else sees the file.
- **An upload never finished** (the browser closed, say) is removed by the
  worker after a day.
- **The link is for one file at one size.** S3 refuses anything bigger, so
  nobody can use the link to upload something else.

### Opening a file

- **Who:** only members of the group can get a download link. Each link
  works for 10 minutes.
- **Website:** pictures and file links point at
  `/api/v1/files/<id>/open`. That address checks that you're signed in,
  then sends the browser on to a fresh S3 link. So the page never holds a
  link that has run out.
- **App:** it asks for a link and opens the file in iOS's built-in viewer
  (Quick Look). That handles photos, PDFs, Word and Excel files, and more.
- **Safety:** web pages and SVG pictures always download instead of
  opening, so an uploaded file can't run code in someone's browser.

### Where the files live, in each place 3den runs

| Where | What stores the files | Why |
|---|---|---|
| **Your Mac** (`make up`) | SeaweedFS, in Docker | No AWS account or internet needed; nothing costs money |
| **CI** (GitHub Actions) | SeaweedFS, in Docker | The browser checks upload and open real files |
| **`make prod-local`** | Nothing: Files says it isn't set up there | It copies the testing server's setup, which has no stand-in |
| **The testing server** | Amazon S3, the new bucket | The real thing |

The server's code is the same everywhere. Only its settings change: on the
Mac they point at SeaweedFS, and on the testing server at the S3 bucket.

### What SeaweedFS is for

- **What it is:** SeaweedFS is free, open-source software that understands
  the same commands as Amazon S3. It runs as one more container in
  `compose.yaml`, next to Postgres and the API.
- **Only for your Mac, CI and `make prod-local`:** the testing server never
  uses it. It talks to real S3.
- **Why have it:**
  - The code can be built and tested without touching AWS.
  - Each Mac has its own files, as each has its own database.
  - Nothing costs money, and nothing is lost if you reset it.
- **Installing:** nothing goes on the Mac itself. It's a Docker image,
  downloaded the first time you run `make up`, like Postgres's. Its files
  are kept in a Docker volume, and `make reset-db` empties it along with the
  database.
- **The address trick:**
  - Caddy (the web server on the Mac) passes any address starting
    `/threeden-files/` on to SeaweedFS.
  - So on the Mac, upload and download links use the same address as the
    website, such as `http://afmstudio.local:8080/threeden-files/…`.
  - They work from the browser, the Simulator, your iPhone and the browser
    checks, with no extra setup.
- **Why not MinIO:** architecture.md first suggested MinIO. Its free version
  is no longer maintained (since Dec 2025) and no longer publishes Docker
  images. Garage was the other choice; SeaweedFS is simpler to run as a
  single container.
- **Its limits:** SeaweedFS isn't S3, so something could work on the Mac and
  not on the testing server. Step 15.8 tries everything on the testing
  server too.

### How the server gets permission to use S3

- **Why not the server's own AWS identity:** the testing server already has
  one (the role `threeden-testing-ec2`), which it uses for its secrets and
  backups. But on purpose, programs inside Docker containers can't use it
  (step 12 of setup checks this). The API runs in a container, so it can't
  use the role.
- **Instead, a key of its own,** the same way email works:
  - A new AWS user, `threeden-testing-files`, may only add, read and delete
    files under `testing/` in the files bucket. Nothing else.
  - Its key is kept in Parameter Store, next to the email password. Every
    deploy hands it to the API.
  - Nobody sees it, and it's never written in the repo.
- **What a leaked key could do:** read, change or delete the group's files
  in that bucket. It can't touch the database, the backups, or anything else
  in AWS. And thanks to versioning (below), a deleted file can still be
  brought back for 30 days.
- **Changing the key:** make a new one, then delete the old one. The
  commands are below, in "Making the bucket."

---

## How Cycle 15 was built (Dec 8)

What changed from the design note while building it:

- **`make prod-local` has no file storage.** It runs the testing server's
  setup, and adding SeaweedFS there would mean a special case on the
  testing server too. Its Files module says "Files isn't set up on this
  server yet."
- **A "move" request for the app.** The iPhone app's generated code can't
  send "no folder" (it leaves empty fields out), so moving a file or folder
  to the top level needed its own request: `PUT /files/{id}/move` and
  `PUT /folders/{id}/move`, where no `to` means the top level.
- **Deleting is done by the database.** A trigger notes every file row that's
  deleted, however it happens (the file, its folder, its module, or the whole
  group). The worker then deletes those files from storage within a minute.
- **A removed Files module keeps its files for a week.** Putting the module
  back on the page brings them back. After a week, the worker deletes them.
- **The module is called "Files" everywhere** on the website now, not
  "Vault," including its top folder.
- **On a server group, the website hides:**
  - new documents, links and module files;
  - Share, Publish, and "Make a copy";
  - photo editing, and Undo after deleting.
- **Photos show as pictures** above the list on the website, as before. Other
  files open in a new tab.
- **The cover photo:** "Upload a photo" in the group's Cover settings uploads
  it to the server. The "which part shows" slider is hidden there, because the
  server doesn't save it yet.
- **The iPhone app shows a list, not a grid.** Photos open in Quick Look like
  any other file. A grid with small pictures waits for the server to make
  small previews (next plan).
- **`make build` rebuilds the worker too.** The worker has its own copy of
  the server image, and it couldn't start without boto3.

Checks:

- 285 server tests pass, 12 of them new for Files.
- 120 app tests pass, 6 of them new.
- A new browser check, `e2e/web_files.py`, acts out the cycle's story in two
  windows: upload, open, make a folder, move, delete. All 163 browser checks
  pass.
- I couldn't try the app's new screens in the Simulator, or try uploads on
  the testing server: that needs a deploy.

### Trying it (step 15.8)

**On your Mac** (`http://afmstudio.local:8080`; reload any open tabs first):

1. As Maya, open 14 Juniper Lane, choose Edit, and add **Files** from the
   module library.
2. Open Files. Choose **+ New → Upload files**, and pick a PDF and a photo.
   Both should show; the photo as a picture above the list.
3. In a second browser (or a private window), sign in as Leo and open
   Juniper's Files. Both files are there. Open each one.
4. As Maya, choose **+ New → Folder**, name it "House", then use **…→ Move**
   on the PDF to put it in House. Leo's page should follow without a reload.
5. Delete the House folder. The PDF goes with it.
6. In Juniper's settings, **Cover → Upload a photo**, then Save. The cover
   shows for Leo too.
7. Try something too big (over 25 MB): it should say how big it is and what
   the limit is.

**On the iPhone** (run the app from Xcode, against your Mac):

1. Open 14 Juniper Lane. The Files card says how many files there are.
2. Tap it. Tap the PDF: it opens in the phone's viewer.
3. Tap **+ → Photo** and pick a photo from your camera roll. It shows up on
   the website, too.
4. Tap **+ → New folder**. Long-press a file to rename it, move it into the
   folder, and back out to the top level.

**On the testing server** (after the deploy): repeat a few of the steps
above. That's the first real use of the S3 bucket.

## Design note (step 15.1)

Written Dec 8. Building waits for your OK at 15.2, because three things
here need it.

### What you're asked to OK

1. **A new S3 bucket** for the testing server's files, and a user whose key
   can reach only that bucket. It costs about 10 cents a month at pilot
   size (see "The cost").
2. **SeaweedFS** as the S3 stand-in on the Mac (above).
3. **boto3,** Amazon's Python library for S3, added to the server's
   packages. It lives inside the server's Docker image, not on the Mac.

### How files are stored

Each Files module on a group's page has its own folders and files, the
same way each Board has its own posts. Files is the prototype's Vault
module, called "Files" on these groups.

| Table | What's in it |
|---|---|
| `folders` | `id`, the group and module, `parent_id` (empty at the top level), `name`, `created_by`, `created_at` |
| `files` | `id`, the group and module, `folder_id`, `name`, `type` (such as `image/jpeg`), `size`, `uploaded_by`, `created_at`, `updated_at`, and `status`: uploading or ready |
| `storage_deletions` | stored files waiting for the worker to delete them from S3 |

- **Names in S3:** a file is stored as `testing/files/<group id>/<file id>`,
  never under the name people gave it. So renaming or moving a file only
  changes the database.
- **Moving folders:** a folder can't go into itself, or into a folder
  inside it.
- **Deleting:**
  - Deleting a folder deletes everything in it.
  - When a file, a Files module or a whole group is deleted, its stored
    files go on the `storage_deletions` list in the same step, and the
    worker deletes them from S3 within a minute.

### Photos

- **Shrunk before upload:** the app and the website shrink photos to at
  most 2,560 pixels on the long side, saved as JPEG. A 12-megapixel iPhone
  photo goes from 3–5 MB to under 1 MB.
- **Hidden details removed:** shrinking also removes details stored inside
  the photo, such as where it was taken.
- **What stays as it is:** most browsers can't read HEIC (the iPhone's photo
  format), so the website stores HEIC photos as they are. PNGs and GIFs are
  stored as they are too.
- **No small previews yet:** the grid shows the shrunk photo itself.
  architecture.md planned for the worker to make small previews; that waits
  for the next plan.

### Limits

- **Sizes:** 25 MB a file and 1 GB a group. The group's total counts
  uploads in progress and the cover picture.
- **Messages:** the server says "This file is 31 MB. Files can be up to
  25 MB." or "Juniper has 40 MB of space left."

### Who can do what

| | Who |
|---|---|
| See and open files | any member |
| Upload, make folders | `createInVault` (members, by default) |
| Rename and move | anyone who can upload |
| Delete a file | whoever uploaded it, or `moderate` (admins) |
| Delete a folder | `moderate`, or whoever made it if everything inside is theirs |
| Change the cover picture | as today: whoever can change the page |

### Live updates and notifications

- **Live:** `{"t": "files", "space": …, "module": …}`. An open Files module
  loads again.
- **Notifications:** none for new files this cycle.

### The cover picture

- **What changes:** the cover can now be an uploaded photo, from "Upload a
  photo" in the page's Appearance.
- **How it's stored:** like any file, but outside every Files module. It
  counts toward the group's 1 GB.
- **Replacing it:** deletes the old photo.
- **App:** it doesn't show covers yet.

### The iPhone app

- **The card:** a Files card on the group's page, showing how many files
  there are and the newest one.
- **The Files screen:**
  - **Browsing:** folders and files, as a list or a grid. Tap a folder to
    go into it; tap a file to open it.
  - **The + button:** New folder, Photo (from Photos), or File (from the
    Files app).
  - **Changing a file:** long-press a file to rename, move or delete it.

### The website

Files appears in the module library on server groups. These stay hidden
there until the next plan: new documents, notes and links, sharing,
publishing, and module files.

### Tests

- **Server tests:** they use a pretend S3 kept in memory, so they're fast
  and need nothing else running.
- **Browser checks:** on the Mac and in CI, they use SeaweedFS. Maya uploads
  the lease and a photo, Leo opens both, then someone moves and deletes one.
- **App tests:** a pretend server, as for the Board.

### The cost

- **S3's prices:**
  - storage: about 2.3 cents a month for each GB;
  - uploads and downloads: a fraction of a cent for each thousand;
  - sending files out to people: free up to 100 GB a month.
- **For the pilot:**
  - a few groups with a few hundred MB: under 10 cents a month;
  - five groups at the full 1 GB each: about 15 cents a month.
- **The budget alarm:** the account's $30 budget alarm covers it.

---

## Making the bucket (step 15.3)

### Run the script

In Terminal, on your Mac:

```bash
cd prod/infra/aws
./files_setup.sh testing --check   # looks only: lists what's missing, changes nothing
./files_setup.sh testing           # lists it again, asks "Make what's missing?", then makes it
./files_setup.sh testing --check   # should end with "Nothing missing."
```

- **It's safe to run again.** It only makes what's missing, and never
  deletes anything.
- **The key is never shown.** It goes straight into Parameter Store.
- **The names it uses** are already in `prod/infra/aws/env/testing.env`
  (`FILES_BUCKET`, `FILES_PREFIX`, `FILES_USER`).
- **Claude ran `--check` on Dec 8:** everything was missing, as expected,
  and the bucket name is free.

The rest of this section shows what the script does, as plain commands.
You don't need to run them; they're here so each setting is easy to read
and check in the AWS console.

### What gets made

| | Name | What it's for |
|---|---|---|
| Bucket | `threeden-files-vs7fy3yw` | The group's files (the same ending as the backup bucket) |
| User | `threeden-testing-files` | Can only add, read and delete under `testing/` in that bucket |
| 2 secrets | `/threeden/testing/FILES_ACCESS_KEY_ID`, `…/FILES_SECRET_ACCESS_KEY` | The user's key, in Parameter Store, for the API |

The bucket's settings, and why:

| Setting | Value | Why |
|---|---|---|
| Public access | all blocked | Nobody can open a file without a link from our server |
| Object ownership | bucket owner only (ACLs off) | No file can be given its own public permission |
| Encryption | SSE-S3 (AWS's own keys) | Files are encrypted on Amazon's disks, at no cost |
| HTTPS only | a bucket policy refusing plain HTTP | Files are never sent unencrypted |
| Versioning | on | A deleted or replaced file is kept |
| Lifecycle | old versions deleted after 30 days; unfinished uploads after 1 day | That's the 30-day "undo," without keeping things forever |
| CORS | uploads and downloads allowed from `https://testing.threeden.com` only | Browsers may send files straight to S3 from our site, and no other |
| Tag | `Project=threeden` | It shows up with the rest of 3den in the AWS bill |

### 1. Names used below

Paste this first. Every later command uses these names.

```bash
export AWS_REGION=us-east-1
BUCKET=threeden-files-vs7fy3yw
SITE=https://testing.threeden.com
FILES_USER=threeden-testing-files
SSM_PATH=/threeden/testing
```

### 2. The bucket

Make it. In `us-east-1`, no location is given:

```bash
aws s3api create-bucket --bucket "$BUCKET"
```

Block all public access:

```bash
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

Turn off per-file permissions, so the bucket's own rules are the only ones:

```bash
aws s3api put-bucket-ownership-controls --bucket "$BUCKET" \
    --ownership-controls 'Rules=[{ObjectOwnership=BucketOwnerEnforced}]'
```

Encrypt everything stored:

```bash
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
    '{"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}, "BucketKeyEnabled": true}]}'
```

Refuse anything not sent over HTTPS:

```bash
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Sid\": \"HTTPSOnly\", \"Effect\": \"Deny\", \"Principal\": \"*\", \"Action\": \"s3:*\",
    \"Resource\": [\"arn:aws:s3:::$BUCKET\", \"arn:aws:s3:::$BUCKET/*\"],
    \"Condition\": {\"Bool\": {\"aws:SecureTransport\": \"false\"}}}]
}"
```

Keep deleted and replaced files:

```bash
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
```

Then clear them out after 30 days, and clear unfinished uploads after a
day:

```bash
aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration '{
  "Rules": [
    {"ID": "old-versions-30-days", "Status": "Enabled", "Filter": {"Prefix": ""},
     "NoncurrentVersionExpiration": {"NoncurrentDays": 30},
     "Expiration": {"ExpiredObjectDeleteMarker": true}},
    {"ID": "unfinished-uploads-1-day", "Status": "Enabled", "Filter": {"Prefix": ""},
     "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}}
  ]
}'
```

Let browsers on the testing site upload and download:

```bash
aws s3api put-bucket-cors --bucket "$BUCKET" --cors-configuration "{
  \"CORSRules\": [{\"AllowedOrigins\": [\"$SITE\"], \"AllowedMethods\": [\"GET\", \"HEAD\", \"PUT\", \"POST\"],
    \"AllowedHeaders\": [\"*\"], \"ExposeHeaders\": [\"ETag\"], \"MaxAgeSeconds\": 3600}]
}"
```

Tag it:

```bash
aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging 'TagSet=[{Key=Project,Value=threeden}]'
```

### 3. The user and its permissions

Make the user:

```bash
aws iam create-user --user-name "$FILES_USER" --tags Key=Project,Value=threeden
```

Let it add, read and delete files under `testing/`, and list only there.
Listing lets the API tell "not there" from "not allowed." It can't delete
the old versions that versioning keeps, so the 30-day undo is safe even
from the API:

```bash
aws iam put-user-policy --user-name "$FILES_USER" --policy-name files --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Sid\": \"Files\", \"Effect\": \"Allow\",
     \"Action\": [\"s3:PutObject\", \"s3:GetObject\", \"s3:DeleteObject\"],
     \"Resource\": \"arn:aws:s3:::$BUCKET/testing/*\"},
    {\"Sid\": \"List\", \"Effect\": \"Allow\", \"Action\": \"s3:ListBucket\",
     \"Resource\": \"arn:aws:s3:::$BUCKET\",
     \"Condition\": {\"StringLike\": {\"s3:prefix\": [\"testing/*\"]}}}
  ]
}"
```

### 4. Its key, straight into Parameter Store

These commands make the key and save it without ever showing it on screen.
The last line forgets it from Terminal.

```bash
read -r key_id secret < <(aws iam create-access-key --user-name "$FILES_USER" \
    --query 'AccessKey.[AccessKeyId,SecretAccessKey]' --output text)
aws ssm put-parameter --name "$SSM_PATH/FILES_ACCESS_KEY_ID" --type SecureString --overwrite --value "$key_id" >/dev/null
aws ssm put-parameter --name "$SSM_PATH/FILES_SECRET_ACCESS_KEY" --type SecureString --overwrite --value "$secret" >/dev/null
unset key_id secret
```

The testing server already reads everything under `/threeden/testing/`, so
it needs no new permission. The next deploy hands the key to the API.

### 5. The bucket's name in the repo

Already done: these lines are in `prod/infra/aws/env/testing.env`, under
"AWS." They aren't secret:

```bash
FILES_BUCKET=threeden-files-vs7fy3yw
FILES_PREFIX=testing/
FILES_USER=threeden-testing-files
```

### 6. Check it

Each command should show the setting just made:

```bash
aws s3api get-public-access-block --bucket "$BUCKET"
aws s3api get-bucket-versioning --bucket "$BUCKET"         # "Status": "Enabled"
aws s3api get-bucket-encryption --bucket "$BUCKET"
aws s3api get-bucket-lifecycle-configuration --bucket "$BUCKET"
aws s3api get-bucket-cors --bucket "$BUCKET"
aws iam list-access-keys --user-name "$FILES_USER"         # one key, Active
aws ssm get-parameters-by-path --path "$SSM_PATH/" \
    --query 'Parameters[].Name' --output text              # names only, never the values
```

### Changing the key later

To change the key:

1. Make a new one with step 4. `--overwrite` replaces the saved one.
2. Deploy, so the API gets the new key.
3. Delete the old key. `aws iam list-access-keys --user-name "$FILES_USER"`
   shows its id, then:

   ```bash
   aws iam delete-access-key --user-name "$FILES_USER" --access-key-id <old id>
   ```

### Taking it all away

If Files is ever dropped, the bucket has to be emptied first, old versions
included. Ask Claude for the commands then, since emptying it can't be
undone.
