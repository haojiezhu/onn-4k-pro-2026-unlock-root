"""Host-only regression tests for NDK selection and compiler startup."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import guide
import host_build
import onn2026 as o
from tools import build_dsu


class NdkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.ndk = Path(temporary.name) / "Android NDK"
        tools = self.ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin"
        tools.mkdir(parents=True)
        (self.ndk / "source.properties").write_text("Pkg.Revision = " + o.PROFILE["ndk_version"] + "\n")
        self.compiler = tools / "armv7a-linux-androideabi28-clang"
        self.compiler.write_text('#!/bin/sh\n"${0%/*}/clang" "$@"\n')
        self.compiler.chmod(0o755)
        clang = tools / "clang-19"
        clang.write_text('#!/bin/sh\n[ "$1" = "--version" ] || exit 2\necho "Android clang version 19.0.1"\n')
        clang.chmod(0o755)
        self.link = tools / "clang"
        self.link.symlink_to(clang.name)

    def test_intact_standalone_ndk_runs_the_selected_compiler(self):
        self.assertEqual(host_build.check_ndk(self.ndk), self.compiler)

    def test_flattened_compiler_link_stops_guide_and_builder_with_repair_instructions(self):
        self.link.unlink()
        self.link.write_text("clang-19")
        self.link.chmod(0o755)
        args = SimpleNamespace(ndk=self.ndk, mkfs_erofs="mkfs.erofs", fsck_erofs="fsck.erofs",
                               secilc="secilc", serial="JUSANDKTEST", slot="_b")
        with patch.dict(os.environ, PATH=""), patch.object(guide.shutil, "which", return_value="/fixture/tool"), \
             patch.object(guide, "check_erofs_tools"), patch.object(build_dsu, "check_erofs_tools"), \
             redirect_stdout(StringIO()):
            for name, run in (("guide setup", lambda: guide.host_setup(args, None)),
                              ("offline build", lambda: build_dsu.build(args))):
                with self.subTest(name=name):
                    with self.assertRaises(o.Stop) as stopped:
                        run()
                    message = str(stopped.exception)
                    self.assertIn("clang-19", message)
                    self.assertIn(str(self.ndk), message)
                    self.assertIn(f'sdkmanager --install "ndk;{o.PROFILE["ndk_version"]}"', message)

    def test_resuming_with_a_replacement_ndk_overrides_only_the_saved_compiler_folder(self):
        saved = {"ndk": str(self.ndk / "old"), "adb_public_key": "/saved/adbkey.pub"}
        with patch.object(guide.connection, "load", return_value={"binding": {}}):
            backend = guide.Backend(SimpleNamespace(ndk=None), self.ndk / "connection.json", None)
        for selected, expected in ((None, Path(saved["ndk"])), (self.ndk, self.ndk)):
            with self.subTest(selected=selected), patch.object(guide.flow, "build_dsu") as build:
                backend.args.ndk = selected
                backend.invoke("build", SimpleNamespace(device=None), saved)
                args = build.call_args.args[1]
                self.assertEqual(args.ndk, expected)
                self.assertEqual(args.adb_public_key, Path(saved["adb_public_key"]))


if __name__ == "__main__":
    unittest.main()
