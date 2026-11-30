# EC2_AFM: three new settings for 3den's testing server

Requirements for EC2_AFM (`github.com/BigTMiami/EC2_AFM`, now 0.15.6),
written Nov 30, 2026 for step 8.3 of
[dev_plan_infrastructure.md](dev_plan_infrastructure.md). You implement
them in EC2_AFM; 3den then uses the new version through
`prod/infra/aws/pyproject.toml`.

| # | Setting | What it's for |
|---|---|---|
| R1 | `metadata_options` | Require IMDSv2 with a hop limit of 1 (decided Nov 30) |
| R2 | `root_volume` | A 20 GB, gp3, encrypted root disk instead of the AMI's 8 GB, unencrypted one |
| R3 | `tracking_file` | Track 3den's instances in their own file, not `familyflask_instances.json` |

Line numbers below are from commit `4cebe2a` and are only there to help
you find things.

---

## Rules for all three

1. **Optional, and nothing changes without them.** A settings file without
   the new keys must launch exactly the same instance as 0.15.6, with the
   same API calls. FamilyFlask's settings files and the ML/job settings
   files must keep working untouched.
2. **Every launch path.** There are two places that build `create_kwargs`
   for `create_instances`:
   - on-demand: `create_ec2_instance`, `ec2_base_tools.py` around line 357
     (used by `create_ec2`, `jobrun_ec2`, `job_ec2`, and the multi-region
     fallback);
   - spot: around line 1171 (used by `spotjob_ec2`).

   R1 and R2 apply to both. The simplest way is one pure function, for
   example `apply_launch_options(create_kwargs, settings, ec2_client)`,
   called from both, so it can be unit tested without AWS.
3. **Check early.** A bad value (a wrong type, an unknown key, a disk
   smaller than the AMI's) fails **before any AWS resource is created**:
   no instance, no Elastic IP, no DNS record. The message names the
   setting and the settings file.
4. **Multi-region (`regions`).** Each region entry merges over the base
   settings, as today. R1 and R2 can sit at the top level (they then apply
   in every region) or in a region entry. R2's root-device lookup uses
   that region's AMI.
5. **The contract stays self-describing:**
   - `schemas/ec2_settings.schema.json` describes each new key (with
     `description`s, so `create_ec2 --describe` lists them);
   - the README has a short section for each;
   - a committed example, `ec2_settings_hardened_example.json`, uses all
     three and is added to `tests/test_schemas.py`'s list of files checked.
6. **Say what it did.** On create, print one line for each new setting in
   use, for example `IMDS: v2 required, hop limit 1`,
   `Root volume: 20 GB gp3, encrypted (/dev/sda1)` and
   `Tracking: prod/infra/aws/threeden_instances.json`.
7. **Version 0.16.0** (new features, nothing breaks), with a git tag
   `v0.16.0`, so 3den can pin it.

---

## R1. `metadata_options`: IMDSv2

**Why:** the instance role's temporary keys are available from the
metadata service at `169.254.169.254`. With IMDSv2 required, a caller first
needs a token from a `PUT` with a special header, which server-side request
forgery bugs can't make. A hop limit of 1 keeps the token from reaching
Docker containers on the instance, so only the host's own scripts (backups,
fetching secrets) can use the role. FamilyFlask's audit item 9 asked for
this.

**Setting.** It's passed through to boto3's `MetadataOptions` as is, with
AWS's own names, like `Tags`:

```json
"metadata_options": {
    "HttpTokens": "required",
    "HttpPutResponseHopLimit": 1,
    "HttpEndpoint": "enabled"
}
```

**Schema:** an object with `additionalProperties: false`, so a misspelled
key fails validation instead of being ignored.

| Key | Type | Allowed |
|---|---|---|
| `HttpTokens` | string | `"optional"`, `"required"` |
| `HttpPutResponseHopLimit` | integer | 1–64 |
| `HttpEndpoint` | string | `"enabled"`, `"disabled"` |
| `InstanceMetadataTags` | string | `"enabled"`, `"disabled"` |
| `HttpProtocolIpv6` | string | `"enabled"`, `"disabled"` |

All keys are optional. If the object is present, it's sent as
`create_kwargs["MetadataOptions"]`. If it's absent or `null`, the key isn't
sent at all.

**Nice to have:** `status_ec2` shows each instance's `HttpTokens` and hop
limit (`instance.metadata_options`).

**Accepted when:**

- A unit test shows the object ends up in `create_kwargs` on both paths,
  and that it's absent when the setting is.
- An unknown key fails schema validation.
- On AWS, `aws ec2 describe-instances --instance-ids <id> --query
  'Reservations[].Instances[].MetadataOptions'` shows `HttpTokens:
  required` and `HttpPutResponseHopLimit: 1`.
- On the instance, `curl -s http://169.254.169.254/latest/meta-data/`
  returns 401, while the two-step token request works:

  ```sh
  TOKEN=$(curl -s -X PUT http://169.254.169.254/latest/api/token \
    -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')
  curl -s -H "X-aws-ec2-metadata-token: $TOKEN" \
    http://169.254.169.254/latest/meta-data/instance-id
  ```

---

## R2. `root_volume`: size, type and encryption of the root disk

**Why:** Canonical's Ubuntu AMIs come with an 8 GB root disk, too small for
Docker images, three releases and backups. And the disk should be encrypted
(FamilyFlask audit item 22).

**Setting:**

```json
"root_volume": {
    "size_gb": 20,
    "volume_type": "gp3",
    "encrypted": true
}
```

| Key | Type | Default if left out | Notes |
|---|---|---|---|
| `size_gb` | integer ≥ 1 | the AMI's size | Must be at least the AMI's root snapshot size |
| `volume_type` | string | the AMI's type | `gp3`, `gp2`, `io1`, `io2`, `st1`, `sc1`, `standard` |
| `encrypted` | boolean | the AMI's setting (or the account default) | `true` with no `kms_key_id` uses the account's `aws/ebs` key |
| `kms_key_id` | string | none | Only allowed with `encrypted: true` |
| `delete_on_termination` | boolean | `true` | 3den keeps its data in S3 backups, so `true` is right there |

Schema: `additionalProperties: false`, and at least one key present.

**How:**

1. Look up the AMI in the region being launched in:
   `ec2_client.describe_images(ImageIds=[ami])["Images"][0]`. Take its
   `RootDeviceName` (`/dev/sda1` for Ubuntu, `/dev/xvda` for Amazon Linux;
   don't hard-code either). Take the root snapshot's `VolumeSize` from its
   `BlockDeviceMappings`.
2. If `size_gb` is less than that size, fail (rule 3) with both numbers in
   the message.
3. Set:

   ```python
   create_kwargs["BlockDeviceMappings"] = [{
       "DeviceName": root_device_name,
       "Ebs": {  # only the keys that were given, plus DeleteOnTermination
           "VolumeSize": 20,
           "VolumeType": "gp3",
           "Encrypted": True,
           "DeleteOnTermination": True,
           # "KmsKeyId": ... when given
       },
   }]
   ```

   Don't include `SnapshotId`. AWS fills it in from the AMI when the device
   name matches the AMI's root device.

The AMI lookup only happens when `root_volume` is set, so other settings
files make no extra API call (rule 1).

**Not needed now:** extra volumes, and gp3 `iops` and `throughput`.

**Accepted when:**

- Unit tests (with a fake `describe_images` answer) show the mapping on
  both paths, with the AMI's root device name, and only the keys given.
- `size_gb` smaller than the AMI's fails before launch.
- `kms_key_id` without `encrypted: true` fails.
- On AWS, `aws ec2 describe-volumes --filters
  Name=attachment.instance-id,Values=<id>` shows `Size: 20`,
  `VolumeType: gp3`, `Encrypted: true`.
- On an Ubuntu instance, `df -h /` shows about 19G. Ubuntu's cloud-init
  grows the partition and file system on first boot by itself.

---

## R3. `tracking_file`: which tracking file to use

**Why:** EC2_AFM always reads and writes `familyflask_instances.json` in
the current folder (`FAMILYFLASK_INSTANCES_FILE`, line 24). Run from 3den's
`prod/infra/aws/`, that would create a file called
`familyflask_instances.json` there.

**Setting:**

```json
"tracking_file": "threeden_instances.json"
```

A **relative path is resolved against the settings file's folder**, not
the current folder. So `instances/testing.json` with `"tracking_file":
"../threeden_instances.json"` always uses `prod/infra/aws/threeden_instances.json`,
wherever the command is run from.

**The environment variable.** Commands given an environment name instead of
a file (`create_ec2 testing`, `delete_ec2 testing`, and `status_ec2`) have
no settings file to read `tracking_file` from. For those, the variable
`EC2_AFM_TRACKING_FILE` names the file (relative paths resolved against the
current folder).

**Which file wins:**

1. `tracking_file` in the settings file, when there is one;
2. otherwise `EC2_AFM_TRACKING_FILE`;
3. otherwise `familyflask_instances.json` in the current folder (today's
   behaviour).

**Everything that uses the file uses that path:**

- `load_familyflask_instances` and `save_familyflask_instances`;
- `track_instance_created` (called from `create_ec2` and the job and spot
  paths) and `track_instance_terminated`;
- `get_settings_file_for_environment`;
- `ec2_instances_status` and `ec2_instances_status_from_tracking`;
- the messages that print the file's name.

Renaming the functions to `load_tracking` and `save_tracking` is up to you.

**Unchanged:**

- the file's format;
- tracking still only happens when the settings have a
  `FAMILY_APP_ENVIRONMENT` tag (3den's settings will carry
  `FAMILY_APP_ENVIRONMENT = testing`);
- `settings_file` in each entry is still the path as typed. 3den's scripts
  always run from `prod/infra/aws/`, so that's fine.

**Accepted when:**

- Unit tests (in a temporary folder) show:
  - settings with `tracking_file` write only that file, resolved against
    the settings file's folder;
  - `EC2_AFM_TRACKING_FILE` is used for an environment name;
  - with neither, `familyflask_instances.json` in the current folder is
    used, as before;
  - `tracking_file` beats the variable.
- Run from `prod/infra/aws/`, a 3den create writes
  `threeden_instances.json` and no `familyflask_instances.json`.
- A FamilyFlask create and delete behave as before.

---

## Testing on AWS (a few cents)

With the new version installed, from any folder:

1. A throwaway settings file:
   - `t4g.nano`;
   - the newest Ubuntu 24.04 arm64 AMI;
   - all three settings, with a `tracking_file` in that folder;
   - no Elastic IP or DNS;
   - a `FAMILY_APP_ENVIRONMENT` tag of `development`.
2. `create_ec2 that-file.json`, then check R1's and R2's AWS commands, and
   SSH in for the `curl` and `df` checks.
3. `delete_ec2 that-file.json`. The tracking file shows the instance as
   terminated, and its disk is gone (`delete_on_termination`).

For 3den's own check, step 8.12 creates the real instance, and
Checkpoint D repeats the same checks.

## What 3den's settings will look like

`prod/infra/aws/instances/testing.json` (step 8.10; the AMI comes from
`refresh_ami.sh`):

```json
{
    "Tags": [
        {"Key": "Name", "Value": "3den testing"},
        {"Key": "FAMILY_APP_ENVIRONMENT", "Value": "testing"}
    ],
    "ami": "ami-…",
    "ami_alias": "/aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id",
    "region_name": "us-east-1",
    "instance_type": "t4g.small",
    "key_name": "threeden-testing",
    "security_groups": ["threeden-testing"],
    "instance_profile": "threeden-testing-ec2",
    "iam_role": "threeden-testing-ec2",
    "show_ssh": true,
    "create_elastic_ip": true,
    "dns_name": "threeden.com",
    "website_name": "testing.threeden.com",
    "metadata_options": {
        "HttpTokens": "required",
        "HttpPutResponseHopLimit": 1,
        "HttpEndpoint": "enabled"
    },
    "root_volume": {"size_gb": 20, "volume_type": "gp3", "encrypted": true},
    "tracking_file": "../threeden_instances.json"
}
```

---

## Noticed while reading (not required)

- `delete_from_host_file` opens `/Users/afm/.ssh/known_hosts` by name.
  `os.path.expanduser("~/.ssh/known_hosts")` would work on any Mac. (It's
  useful to 3den: `delete_ec2` already clears `testing.threeden.com`'s old
  host key.)
- `delete_ec2_instance` terminates **every** running instance whose `Name`
  tag matches the settings' first tag. 3den's `Name` ("3den testing") is
  unique, but it's worth knowing before giving two settings files the same
  name.
- `create_instance_profile_with_role_from_settings` creates the instance
  profile if it's missing and adds the role to it, but the role must
  already exist. 3den's `aws_groundwork.sh` creates the role and its
  policy first, using the names above.
