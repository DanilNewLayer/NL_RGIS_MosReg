# Публикация NL_RGIS_MosReg

Плагин готов к публикации в GitHub и в репозиторий QGIS Plugins.
Версия — `1.0.0`, лицензия GPL-2.0.

## Что должно быть на GitHub

- публичный репозиторий `https://github.com/DanilNewLayer/NL_RGIS_MosReg`;
- исходники плагина в корне репозитория;
- `metadata.txt` с рабочими `homepage`, `repository`, `tracker`;
- `README.md` с английским описанием;
- `LICENSE`, `CHANGELOG.md`, `icon.png`;
- тег `v1.0.0` и GitHub Release с ZIP.

Сейчас `metadata.txt` ссылается на
`DanilNewLayer/NL_RGIS_MosReg`. Если репозиторий будет называться иначе,
поправьте `homepage`, `repository` и `tracker` до публикации. На момент
подготовки страница репозитория ещё не создана — создайте пустой
репозиторий на GitHub до первого пуша.

## 1. Первый коммит и пуш

Репозиторий уже инициализирован локально, коммит и тег `v1.0.0` созданы,
remote `origin` добавлен. Осталось создать пустой репозиторий на GitHub
и выполнить:

```powershell
cd "C:\Users\62209\OneDrive\Documents\deepseek-harness\default-workspace\NL_RGIS_MosReg"

git remote -v
git push -u origin main
git push origin v1.0.0
```

Если remote ещё не добавлен:

```powershell
git remote add origin https://github.com/DanilNewLayer/NL_RGIS_MosReg.git
```

Если репозиторий создаётся с нуля заново:

```powershell
git init -b main
git add .
git commit -m "NL_RGIS_MosReg 1.0.0"
git remote add origin https://github.com/DanilNewLayer/NL_RGIS_MosReg.git
git push -u origin main
git tag v1.0.0
git push origin v1.0.0
```

Тег `v1.0.0` запускает GitHub Actions:
`.github/workflows/release.yml` проверит `metadata.txt`, соберёт
`NL_RGIS_MosReg.zip`, проверит структуру и приложит файл к Release.

## 2. Локальная сборка ZIP

ZIP для QGIS должен содержать одну верхнюю папку `NL_RGIS_MosReg`
с `metadata.txt`, `__init__.py` и `icon.png` внутри.

```powershell
cd "C:\Users\62209\OneDrive\Documents\deepseek-harness\default-workspace"

$stage = Join-Path $env:TEMP "NL_RGIS_MosReg"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage | Out-Null
Get-ChildItem "NL_RGIS_MosReg" -Force | Where-Object {
    $_.Name -notin @(".git", ".github", ".gitignore", "__pycache__", "build", "dist")
} | ForEach-Object {
    Copy-Item $_.FullName -Destination $stage -Recurse -Force
}
Compress-Archive -Path $stage -DestinationPath "NL_RGIS_MosReg.zip" -Force
Compress-Archive -Path $stage -DestinationPath "NL_RGIS_MosReg-1.0.0.zip" -Force

python "NL_RGIS_MosReg\.github\scripts\validate_plugin.py" `
    --zip "NL_RGIS_MosReg.zip" --expected-version "1.0.0"
```

Проверка не должна находить `__pycache__`, `.pyc`, `.git`, `.zip`,
а `icon.png` должен быть 64×64.

## 3. Загрузка в QGIS Plugins

1. Откройте <https://plugins.qgis.org/plugins/add/>.
2. Войдите в аккаунт QGIS Plugins.
3. Загрузите **`NL_RGIS_MosReg.zip`** (без версии в имени).
4. Проверьте, что описание, автор и версия подтянулись из `metadata.txt`.
5. Подтвердите чек-лист:
   - ZIP содержит одну папку `NL_RGIS_MosReg`;
   - репозиторий публичен и содержит тот же код;
   - английское описание есть в `description` и `about`;
   - `homepage`, `tracker`, `repository` открываются;
   - плагин проверен в QGIS 3.22+ (фактически — 3.38.2);
   - email `newlayer@ro.ru` актуален.
6. Отправьте плагин на проверку.

## 4. Чек-лист перед отправкой

- [ ] Создан публичный GitHub-репозиторий и запушен `main`.
- [ ] Запушен тег `v1.0.0`, Release содержит `NL_RGIS_MosReg.zip`.
- [ ] `metadata.txt`: `version=1.0.0`, `qgisMinimumVersion=3.22`.
- [ ] `icon.png` — 64×64 PNG.
- [ ] В ZIP нет `.git`, `.github`, `__pycache__`, `.pyc`, `.zip`.
- [ ] ZIP меньше 25 МБ.
- [ ] Плагин открывается: **Модули → Модули newlayer.ru → NL_RGIS_MosReg**.
- [ ] Логотип ведёт на <https://newlayer.ru/>.
- [ ] Слои и основы загружаются, поля атрибутов английские.
- [ ] `legend_code` у ПЗЗ содержит `Ж-1`, `О-3` и т. п.

## 5. Следующие версии

1. Поднимите `version` в `metadata.txt`.
2. Допишите раздел в `CHANGELOG.md`.
3. Проверьте пакет:
   `python .github/scripts/validate_plugin.py --expected-version X.Y.Z`.
4. Соберите ZIP и отправьте в QGIS Plugins.
5. Поставьте тег `vX.Y.Z` и запушьте — GitHub Actions соберёт релиз.
