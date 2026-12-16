#!/bin/bash
# One-time setup per session: voice model + python deps
set -e
pip install --break-system-packages -q kokoro-onnx soundfile
mkdir -p /home/claude/tts
cd /home/claude/tts
[ -s kokoro.onnx ] || curl -sL -o kokoro.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx
[ -s voices.bin ] || curl -sL -o voices.bin https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
echo "setup ok"
