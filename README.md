---
title: ArabLingo
emoji: 📖
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 8000
pinned: false
short_description: Arabic translation & learning prototype for expert testing
---
# ArabLingo

**ArabLingo** is an AI-powered Arabic language assistant designed to help non-native Arabic speakers understand Arabic dialects, expressions, and meanings.

## Features
- Translate between Arabic dialects and Modern Standard Arabic.
- Understand words and expressions according to context.
- Identify Arabic dialects.
- Display meanings, synonyms, examples, and pronunciation.
- Extract Arabic text from images using OCR.
- Save favorite words and expressions.
- Allow experts to suggest corrections and improvements.

## Technologies
- **Python & FastAPI:** Backend development.
- **CAMeL Tools:** Arabic linguistic analysis.
- **Mishkal:** Arabic diacritization.
- **Tesseract OCR:** Text extraction from images.
- **Claude Haiku 5.5:** AI-powered translation and language understanding.
- **Neon PostgreSQL:** Database for expert corrections.
- **GitHub:** Version control.
- **Render:** Application deployment.

## Project Status
The application is deployed and connected to its AI provider. It supports Arabic text processing, dialect understanding, translation, and expert correction suggestions.

## Live Application
https://arablingo.onrender.com

## Source Code
https://github.com/fati3itomi-dotcom/ArabLingo
docs/             evaluation report, AI integration, architecture, OpenAPI
scripts/setup.sh
Dockerfile, docker-compose.yml
```
