# Маяк · native SwiftUI

Без внешних зависимостей. Нужен Xcode с iOS Simulator SDK, Mac arm64.

```bash
bash scripts/build-mobile.sh
# На Mac должен работать API (в другом терминале: npm start).
xcrun simctl list devices available
xcrun simctl boot <DEVICE_UUID>
xcrun simctl bootstatus <DEVICE_UUID> -b
xcrun simctl install booted apps/mobile/build/Mayak.app
xcrun simctl launch booted dev.mayak.booking
```

Сборка: `apps/mobile/build/Mayak.app`; архив: `results/mobile-simulator.zip`.
Это **arm64 iOS Simulator**, не подписанный IPA для iPhone / App Store.
При отсутствии runtime установите его через Xcode → Settings → Components.

API по умолчанию: `http://localhost:8131`, адрес меняется в настройках приложения.
В симуляторе localhost указывает на Mac. Для удалённого API используйте HTTPS.
Список комнат и доступность приходят из API; схема — условное представление.
Чат показывает инструменты, источники и отдельное явное подтверждение брони.
Ошибки сети, ответа сервера и контракта отображаются пользователю.
`DEMO` — сценарный провайдер, не свидетельство работы живой модели.

Проверка **точного URLSession-моделя приложения** на macOS (не UI-тест iOS):

```bash
npm start
# В другом терминале; создаст одну тестовую бронь на случайную далёкую дату:
bash scripts/build-mobile-smoke.sh
```

Подтверждённые проверки и ограничения: `verification.log`.
