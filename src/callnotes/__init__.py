"""Record a call, transcribe it locally, and summarize it.

Reading order: models, config, storage, wav, audio, transcription, summary, report,
page, services, cli. Each module only uses modules that come before it in this list.
"""
