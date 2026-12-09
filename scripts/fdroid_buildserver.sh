#!/usr/bin/env bash
# Entrypoint for the disposable buildserver container in fdroid-buildserver.yml.
set -euo pipefail

source /etc/profile.d/bsenv.sh
export GIT_TERMINAL_PROMPT=0

# Use the fdroidserver revision that provisioned the pinned image.
fdroid_revision=526c674c53f010878d3837adfe515866b475feef
fdroid_source=https://gitlab.com/fdroid/fdroidserver.git
echo "F-Droid source: $fdroid_source @ $fdroid_revision"
git init -q "$fdroidserver"
git -C "$fdroidserver" -c transfer.fsckObjects=true fetch --depth=1 "$fdroid_source" "$fdroid_revision"
git -C "$fdroidserver" checkout -q --detach FETCH_HEAD
export PATH="$fdroidserver:$PATH"
fdroid --version

# Match the SDK basics in fdroiddata's build job. Briefcase uses version 19.0
# and cibuildwheel's Android helper calls the SDK manager through "latest".
sdkmanager "platform-tools" "build-tools;31.0.0" "build-tools;36.0.0" "cmdline-tools;19.0"
if [[ ! -e "$ANDROID_HOME/cmdline-tools/latest" ]]; then
  ln -s 19.0 "$ANDROID_HOME/cmdline-tools/latest"
fi
test -x "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"

app_id=io.github.heocr.heocr_mobile
work="$home_vagrant/build-probe"
mkdir -p "$work/metadata"
cd "$work"
printf 'sdk_path: %s\n' "$ANDROID_HOME" > config.yml
chmod 0600 config.yml

commit=$(python3 - "$app_id" <<'PYTHON'
import sys
from pathlib import Path

from ruamel.yaml import YAML

app_id = sys.argv[1]
recipe = Path("metadata", f"{app_id}.yml")
yaml = YAML(typ="safe")
metadata = yaml.load(Path("/source/docs/stores/fdroid", recipe.name))
build, = metadata["Builds"]
build.pop("disable", None)
yaml.default_flow_style = False
yaml.dump(metadata, recipe)
print(build["commit"])
PYTHON
)
[[ $commit =~ ^[0-9a-f]{40}$ ]]
cp "metadata/$app_id.yml" /evidence/probe-metadata.yml
chown -R vagrant:vagrant "$work"

# The production host stages the app checkout before starting the guest build.
# The pinned fdroidserver reads SOURCE_DATE_EPOCH from it before preparing sources.
sudo --user vagrant --set-home env PYTHONPATH="$fdroidserver" \
  python3 - "$app_id" "$commit" <<'PY'
import sys

from fdroidserver import common, metadata

app_id, commit = sys.argv[1:]
common.read_config()
app = metadata.read_metadata()[app_id]
vcs = common.getvcs(app.RepoType, app.Repo, common.get_build_dir(app))
vcs.gotorevision(commit)
PY

# As in fdroiddata CI, let fdroid run the recipe's sudo phase and drop sudo
# before scanning and building. The workspace is inside this one-shot container.
sudo --user vagrant --set-home env \
  PATH="$PATH" ANDROID_HOME="$ANDROID_HOME" PYTHONUNBUFFERED=1 \
  fdroid build --verbose --test --on-server --refresh-scanner --no-tarball --no-refresh "$app_id"

apk="tmp/${app_id}_40700.apk"
cp "$apk" /evidence/rebuilt.apk
sha256sum /evidence/rebuilt.apk
"$ANDROID_HOME/build-tools/36.0.0/aapt" dump badging "$apk" > /evidence/badging.txt
"$ANDROID_HOME/build-tools/36.0.0/aapt" dump permissions "$apk" > /evidence/permissions.txt
if grep -E 'android.permission.(INTERNET|ACCESS_NETWORK_STATE)' /evidence/permissions.txt; then
  exit 1
fi
fdroid scanner --verbose --exit-code "$apk"
