"""接入协议：请求形状的实现注册表。

一条协议一个文件：

    protocols/
    ├── chat/       文字（openai-chat …）
    ├── speech/     语音条（breeze-tts / minimax-tts / openai-speech …）
    └── realtime/   通话（qwen-live / openai-realtime …）

新增一条协议 = 在对应目录加一个文件导出 ADAPTER + 在 registry.py 登记一行。
调用方按协议 key 取适配器，不按厂商名分支。
"""
