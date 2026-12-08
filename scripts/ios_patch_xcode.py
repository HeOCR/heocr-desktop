#!/usr/bin/env python3
"""Add HeOCR's frameworks and Share extension to the generated Briefcase project."""

import hashlib
import json
import plistlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "build/mobile/ios/xcode/HeOCR.xcodeproj/project.pbxproj"
INFO = PROJECT.parent.parent / "HeOCR/HeOCR-Info.plist"
INSTALL_PYTHON = "install_python Support/Python.xcframework app app_packages\n"
EMBED = "/bin/sh \"$PROJECT_DIR/../../../../scripts/ios_embed_frameworks.sh\"\n"
SHARE_SOURCE = "../../../../ios/share"
SHARE_GROUP = "group.io.github.heocr.mobile"


def add_share_target(project, info):
    objects = project["objects"]
    root_id = project["rootObject"]
    root = objects[root_id]
    app_id, = (key for key in root["targets"] if objects[key]["name"] == "HeOCR")
    app = objects[app_id]
    target_id = hashlib.sha1(b"HeOCR Share target").hexdigest()[:24].upper()
    versions = {"CURRENT_PROJECT_VERSION": info["CFBundleVersion"],
                "MARKETING_VERSION": info["CFBundleShortVersionString"]}
    if target_id in root["targets"]:
        config_list = objects[target_id]["buildConfigurationList"]
        for key in objects[config_list]["buildConfigurations"]:
            objects[key]["buildSettings"].update(versions)
        return

    def add(label, isa, **fields):
        key = hashlib.sha1(f"HeOCR Share {label}".encode()).hexdigest()[:24].upper()
        if key in objects:
            raise ValueError(f"Duplicate Xcode object for {label}")
        objects[key] = dict(isa=isa, **fields)
        return key

    source_refs = []
    sources = []
    for filename in ("ShareInbox.swift", "ShareViewController.swift"):
        reference = add(filename, "PBXFileReference", path=filename, sourceTree="<group>",
                        lastKnownFileType="sourcecode.swift")
        source_refs.append(reference)
        sources.append(add(f"compile {filename}", "PBXBuildFile", fileRef=reference))
    group = add("source group", "PBXGroup", name="Share", path=SHARE_SOURCE, sourceTree="SOURCE_ROOT",
                children=source_refs)
    objects[root["mainGroup"]]["children"].append(group)

    product = add("product", "PBXFileReference", path="HeOCRShare.appex", sourceTree="BUILT_PRODUCTS_DIR",
                  explicitFileType="wrapper.app-extension", includeInIndex="0")
    objects[root["productRefGroup"]]["children"].append(product)
    compile_sources = add("sources", "PBXSourcesBuildPhase", files=sources, buildActionMask="2147483647",
                          runOnlyForDeploymentPostprocessing="0")
    configs = []
    entitlements = f"{SHARE_SOURCE}/ShareGroup.entitlements"
    for config_id in objects[app["buildConfigurationList"]]["buildConfigurations"]:
        config = objects[config_id]
        app_settings = config["buildSettings"]
        app_settings["CODE_SIGN_ENTITLEMENTS"] = entitlements
        settings = {
            "APPLICATION_EXTENSION_API_ONLY": "YES",
            "CODE_SIGN_ENTITLEMENTS": entitlements,
            "CODE_SIGN_STYLE": "Automatic",
            "GENERATE_INFOPLIST_FILE": "NO",
            "HEOCR_SHARE_GROUP": SHARE_GROUP,
            "INFOPLIST_FILE": f"{SHARE_SOURCE}/Info.plist",
            "IPHONEOS_DEPLOYMENT_TARGET": app_settings["IPHONEOS_DEPLOYMENT_TARGET"],
            "LD_RUNPATH_SEARCH_PATHS": "$(inherited) @executable_path/../../Frameworks",
            "PRODUCT_BUNDLE_IDENTIFIER": app_settings["PRODUCT_BUNDLE_IDENTIFIER"] + ".share",
            "PRODUCT_NAME": "HeOCRShare",
            "SKIP_INSTALL": "YES",
            "SWIFT_VERSION": "5.0",
            **versions,
        }
        configs.append(add(config["name"], "XCBuildConfiguration", name=config["name"], buildSettings=settings))
    config_list = add("configurations", "XCConfigurationList", buildConfigurations=configs,
                      defaultConfigurationIsVisible="0", defaultConfigurationName="Release")
    objects[target_id] = dict(isa="PBXNativeTarget", name="HeOCRShare", productName="HeOCRShare",
                              productType="com.apple.product-type.app-extension", productReference=product,
                              buildConfigurationList=config_list, buildPhases=[compile_sources],
                              buildRules=[], dependencies=[])
    root["targets"].append(target_id)
    attributes = root.setdefault("attributes", {}).setdefault("TargetAttributes", {})
    for key in (app_id, target_id):
        capabilities = attributes.setdefault(key, {}).setdefault("SystemCapabilities", {})
        capabilities["com.apple.ApplicationGroups.iOS"] = {"enabled": "1"}
    proxy = add("dependency proxy", "PBXContainerItemProxy", containerPortal=root_id, proxyType="1",
                remoteGlobalIDString=target_id, remoteInfo="HeOCRShare")
    app["dependencies"].append(add("dependency", "PBXTargetDependency", target=target_id, targetProxy=proxy))
    embedded = add("embedded product", "PBXBuildFile", fileRef=product,
                   settings={"ATTRIBUTES": ["CodeSignOnCopy", "RemoveHeadersOnCopy"]})
    app["buildPhases"].append(add("embed extension", "PBXCopyFilesBuildPhase", name="Embed Share Extension",
                                  dstPath="", dstSubfolderSpec="13", files=[embedded],
                                  buildActionMask="2147483647", runOnlyForDeploymentPostprocessing="0"))


def main():
    # Record HeOCR's approved encryption exemption in the generated iOS plist.
    info = plistlib.loads(INFO.read_bytes())
    info["ITSAppUsesNonExemptEncryption"] = False
    info["HeOCRShareGroup"] = SHARE_GROUP
    INFO.write_bytes(plistlib.dumps(info, sort_keys=False))
    project = json.loads(subprocess.check_output(["plutil", "-convert", "json", "-o", "-", PROJECT]))
    phase, = (obj for obj in project["objects"].values() if obj.get("name") == "Process Python libraries")
    source = phase["shellScript"]
    if EMBED not in source:
        if source.count(INSTALL_PYTHON) != 1:
            raise SystemExit("Review the Briefcase Xcode template's Process Python libraries phase")
        phase["shellScript"] = source.replace(INSTALL_PYTHON, INSTALL_PYTHON + EMBED)
    add_share_target(project, info)
    PROJECT.write_bytes(plistlib.dumps(project, sort_keys=False))


if __name__ == "__main__":
    main()
