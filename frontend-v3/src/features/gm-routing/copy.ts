import type { AppLocale } from '@/i18n'

export interface GmRoutingCopy {
  title: string
  serverMode: string
  serverModeHint: string
  userMode: string
  userModeHint: string
  executorLabel: string
  executorLabelHint: string
  followServer: string
  followServerHint: string
  save: string
  cancel: string
  reload: string
  loading: string
  error: string
  stale: string
  configure: string
  effectiveTitle: string
  effectiveServer: string
  effectiveUser: string
  effectiveClient: string
  online: string
  offline: string
  offlineHint: string
  applicationModel: string
  serverFallbackReady: string
  serverFallbackOff: string
  unavailable: string
  // 执行器（GM 浏览器本地）
  executorTitle: string
  executorIntro: string
  executorEnabled: string
  executorBaseUrl: string
  executorModel: string
  executorCheckModel: string
  executorCheckModelHint: string
  executorApiKey: string
  executorApiKeyHint: string
  executorCorsHint: string
  executorSave: string
  executorReady: string
  executorOff: string
  executorTest: string
  executorTestOk: string
  // 手动兜底
  manualTitle: string
  manualIntro: string
  manualPromptLabel: string
  manualCopy: string
  manualResultLabel: string
  manualSubmit: string
  manualReportError: string
  manualPlaceholder: string
  taskRunning: string
  taskKindNarrative: string
  taskKindCheck: string
  taskKindOther: string
  reasonGmOffline: string
  reasonModelUnavailable: string
  reasonUnsupported: string
}

const en: GmRoutingCopy = {
  title: 'GM source', serverMode: 'Server GM', serverModeHint: 'Every GM call uses the model configured on this server.',
  userMode: 'User GM (this seat)', userModeHint: 'Generation runs on this GM browser: your local model or your own API key. Only results return to the server.',
  executorLabel: 'Executor note (optional)', executorLabelHint: 'Shown on the routing card, e.g. "5070Ti · Qwen". Not sent anywhere else.',
  followServer: 'Fall back to the server model',
  followServerHint: 'When you disconnect or your executor fails, the server main model keeps the game running.',
  save: 'Save', cancel: 'Cancel', reload: 'Reload', loading: 'Loading…',
  error: 'Could not load or save GM routing. Reload and try again.', stale: 'Settings changed elsewhere. Reload and retry.',
  configure: 'Configure', effectiveTitle: 'Current GM',
  effectiveServer: 'Server model', effectiveUser: 'User GM (your browser)', effectiveClient: 'client executor',
  online: 'online', offline: 'offline',
  offlineHint: 'You are offline: the server GM is hosting this game.',
  applicationModel: 'Server main model', serverFallbackReady: 'Server fallback active', serverFallbackOff: 'Server fallback disabled',
  unavailable: 'Unavailable',
  executorTitle: 'GM executor (this browser)',
  executorIntro: 'Tasks arrive while this page is open; your machine runs the model. Config stays in this browser only.',
  executorEnabled: 'Auto-run tasks with my model',
  executorBaseUrl: 'OpenAI-compatible endpoint', executorModel: 'Narration model',
  executorCheckModel: 'Check model (optional)', executorCheckModelHint: 'Small local model for checks; empty = same as narration model.',
  executorApiKey: 'API key (optional)', executorApiKeyHint: 'Only needed for cloud APIs. Stored in this browser, never sent to the game server.',
  executorCorsHint: 'Local inference needs CORS: Ollama → set OLLAMA_ORIGINS=*; LM Studio → enable CORS in server settings.',
  executorSave: 'Save executor', executorReady: 'Executor ready', executorOff: 'Executor off (manual mode)',
  executorTest: 'Test', executorTestOk: 'Executor reachable',
  manualTitle: 'GM task', manualIntro: 'Run this prompt with any tool you like, then paste the result back.',
  manualPromptLabel: 'Prompt', manualCopy: 'Copy prompt', manualResultLabel: 'Result', manualSubmit: 'Submit result',
  manualReportError: 'Report failure', manualPlaceholder: 'Paste the model output here…',
  taskRunning: 'Your model is generating…',
  taskKindNarrative: 'Narration', taskKindCheck: 'Check', taskKindOther: 'GM task',
  reasonGmOffline: 'User GM offline — using the server model',
  reasonModelUnavailable: 'No GM model available; reconnect or fix the configuration',
  reasonUnsupported: 'Saved routing is not supported by this server',
}

const zh: GmRoutingCopy = {
  title: 'GM 来源', serverMode: '服务端 GM', serverModeHint: '所有 GM 生成由服务端配置的模型完成。',
  userMode: 'user GM（本席位）', userModeHint: '生成任务下达到你的浏览器：用你本机的模型或你自己的 API key 完成，仅把结果回传服务端。',
  executorLabel: '执行器备注（可选）', executorLabelHint: '显示在状态卡上，如「5070Ti · Qwen」；只存本局存档。',
  followServer: '允许回退服务端模型',
  followServerHint: '你掉线或执行器失败时，服务端主模型接管对局，避免中断。',
  save: '保存', cancel: '取消', reload: '重新加载', loading: '加载中…',
  error: 'GM 路由读取或保存失败，请重新加载后重试。', stale: '配置已被其他会话修改，请重新加载后再试。',
  configure: '配置', effectiveTitle: '当前 GM',
  effectiveServer: '服务端模型', effectiveUser: 'user GM（你的浏览器）', effectiveClient: '浏览器执行器',
  online: '在线', offline: '离线',
  offlineHint: '你当前离线：本局正由服务端 GM 主持。',
  applicationModel: '服务端主模型', serverFallbackReady: '服务端兜底已启用', serverFallbackOff: '服务端兜底已关闭',
  unavailable: '不可用',
  executorTitle: 'GM 执行器（本浏览器）',
  executorIntro: '对局页打开时任务自动到达，由你这台机器跑模型；配置只存在本浏览器。',
  executorEnabled: '用我的模型自动执行任务',
  executorBaseUrl: 'OpenAI 兼容端点', executorModel: '叙事模型',
  executorCheckModel: '检定模型（可选）', executorCheckModelHint: '本地小模型跑判定；留空则与叙事模型相同。',
  executorApiKey: 'API Key（可选）', executorApiKeyHint: '仅云 API 需要。只存本浏览器，绝不发给对局服务器。',
  executorCorsHint: '本地推理需允许跨源：Ollama 设 OLLAMA_ORIGINS=*；LM Studio 在服务设置里开启 CORS。',
  executorSave: '保存执行器', executorReady: '执行器就绪', executorOff: '执行器未启用（手动模式）',
  executorTest: '测试', executorTestOk: '执行器可达',
  manualTitle: 'GM 任务', manualIntro: '用任意工具跑下面的提示词，把结果粘贴回来即可。',
  manualPromptLabel: '提示词', manualCopy: '复制提示词', manualResultLabel: '结果', manualSubmit: '提交结果',
  manualReportError: '上报失败', manualPlaceholder: '把模型输出粘贴到这里…',
  taskRunning: '你的模型正在生成…',
  taskKindNarrative: '叙事', taskKindCheck: '检定', taskKindOther: 'GM 任务',
  reasonGmOffline: 'user GM 离线，正在使用服务端模型',
  reasonModelUnavailable: '暂无可用 GM 模型，请重新连接或修复配置',
  reasonUnsupported: '存档中的路由配置不受当前服务端支持',
}

const ja: GmRoutingCopy = {
  title: 'GM の来源', serverMode: 'サーバー GM', serverModeHint: 'すべての GM 生成はサーバー設定のモデルで行われます。',
  userMode: 'user GM（この席）', userModeHint: '生成タスクはこの GM ブラウザーへ届き、あなたのローカルモデル / 自分の API キーで実行されます。結果のみサーバーへ返ります。',
  executorLabel: '実行メモ（任意）', executorLabelHint: 'ステータスカードに表示されます（例: 5070Ti · Qwen）。',
  followServer: 'サーバーモデルへフォールバック',
  followServerHint: '切断や実行エラー時、サーバーのメインモデルがゲームを継続します。',
  save: '保存', cancel: 'キャンセル', reload: '再読込', loading: '読込中…',
  error: 'GM ルーティングの読み込みまたは保存に失敗しました。再読込して再試行してください。',
  stale: '設定が別のセッションで変更されました。再読込して再試行してください。',
  configure: '設定', effectiveTitle: '現在の GM',
  effectiveServer: 'サーバーモデル', effectiveUser: 'user GM（このブラウザー）', effectiveClient: 'ブラウザー実行',
  online: 'オンライン', offline: 'オフライン',
  offlineHint: '現在オフラインのため、サーバー GM が進行しています。',
  applicationModel: 'サーバーのメインモデル', serverFallbackReady: 'サーバーフォールバック有効', serverFallbackOff: 'サーバーフォールバック無効',
  unavailable: '利用不可',
  executorTitle: 'GM 実行（このブラウザー）',
  executorIntro: 'ページを開いている間にタスクが届き、このマシンでモデルを実行します。設定はこのブラウザーのみに保存。',
  executorEnabled: '自分のモデルで自動実行',
  executorBaseUrl: 'OpenAI 互換エンドポイント', executorModel: 'ナラーションモデル',
  executorCheckModel: '判定モデル（任意）', executorCheckModelHint: 'ローカル小モデル用。空欄でナラーションと同じ。',
  executorApiKey: 'API キー（任意）', executorApiKeyHint: 'クラウド API のみ。このブラウザーにのみ保存され、ゲームサーバーへは送信されません。',
  executorCorsHint: 'ローカル推論は CORS 許可が必要: Ollama は OLLAMA_ORIGINS=*、LM Studio はサーバー設定で CORS 有効化。',
  executorSave: '実行設定を保存', executorReady: '実行OK', executorOff: '実行オフ（手動モード）',
  executorTest: 'テスト', executorTestOk: '到達確認',
  manualTitle: 'GM タスク', manualIntro: '好きなツールでプロンプトを実行し、結果を貼り付けてください。',
  manualPromptLabel: 'プロンプト', manualCopy: 'コピー', manualResultLabel: '結果', manualSubmit: '結果を送信',
  manualReportError: '失敗を報告', manualPlaceholder: 'モデルの出力をここに貼り付け…',
  taskRunning: 'モデル生成中…',
  taskKindNarrative: 'ナラーション', taskKindCheck: '判定', taskKindOther: 'GM タスク',
  reasonGmOffline: 'user GM オフラインのためサーバーモデルを使用中',
  reasonModelUnavailable: '利用できる GM モデルがありません。再接続または設定を修正してください',
  reasonUnsupported: '保存されたルーティングはこのサーバーで未対応です',
}

const de: GmRoutingCopy = {
  title: 'GM-Quelle', serverMode: 'Server-GM', serverModeHint: 'Jede GM-Generierung läuft über das auf dem Server konfigurierte Modell.',
  userMode: 'User-GM (dieser Platz)', userModeHint: 'Generierungsaufgaben erreichen diesen GM-Browser: dein lokales Modell oder dein eigener API-Key; nur das Ergebnis geht zurück.',
  executorLabel: 'Executor-Notiz (optional)', executorLabelHint: 'Wird auf der Statuskarte angezeigt, z. B. „5070Ti · Qwen".',
  followServer: 'Auf Servermodell zurückfallen',
  followServerHint: 'Bei Disconnect oder Executor-Fehler führt das Server-Hauptmodell weiter.',
  save: 'Speichern', cancel: 'Abbrechen', reload: 'Neu laden', loading: 'Wird geladen…',
  error: 'GM-Routing konnte nicht geladen oder gespeichert werden. Neu laden und erneut versuchen.',
  stale: 'Einstellungen wurden anderswo geändert. Neu laden und erneut versuchen.',
  configure: 'Konfigurieren', effectiveTitle: 'Aktueller GM',
  effectiveServer: 'Servermodell', effectiveUser: 'User-GM (dein Browser)', effectiveClient: 'Browser-Executor',
  online: 'online', offline: 'offline',
  offlineHint: 'Du bist offline: Der Server-GM leitet dieses Spiel.',
  applicationModel: 'Server-Hauptmodell', serverFallbackReady: 'Server-Fallback aktiv', serverFallbackOff: 'Server-Fallback deaktiviert',
  unavailable: 'Nicht verfügbar',
  executorTitle: 'GM-Executor (dieser Browser)',
  executorIntro: 'Solange diese Seite offen ist, kommen Aufgaben hier an; deine Maschine führt das Modell aus. Konfiguration bleibt nur in diesem Browser.',
  executorEnabled: 'Aufgaben automatisch mit meinem Modell ausführen',
  executorBaseUrl: 'OpenAI-kompatibler Endpunkt', executorModel: 'Erzählmodell',
  executorCheckModel: 'Prüfungsmodell (optional)', executorCheckModelHint: 'Lokales kleines Modell für Proben; leer = wie Erzählmodell.',
  executorApiKey: 'API-Key (optional)', executorApiKeyHint: 'Nur für Cloud-APIs. Bleibt in diesem Browser, geht nie an den Spielserver.',
  executorCorsHint: 'Lokale Inferenz braucht CORS: Ollama → OLLAMA_ORIGINS=*; LM Studio → CORS in den Servereinstellungen aktivieren.',
  executorSave: 'Executor speichern', executorReady: 'Executor bereit', executorOff: 'Executor aus (manuell)',
  executorTest: 'Testen', executorTestOk: 'Executor erreichbar',
  manualTitle: 'GM-Aufgabe', manualIntro: 'Führe den Prompt mit einem beliebigen Tool aus und füge das Ergebnis ein.',
  manualPromptLabel: 'Prompt', manualCopy: 'Prompt kopieren', manualResultLabel: 'Ergebnis', manualSubmit: 'Ergebnis senden',
  manualReportError: 'Fehler melden', manualPlaceholder: 'Modell-Ausgabe hier einfügen…',
  taskRunning: 'Dein Modell generiert…',
  taskKindNarrative: 'Erzählung', taskKindCheck: 'Probe', taskKindOther: 'GM-Aufgabe',
  reasonGmOffline: 'User-GM offline – Servermodell wird verwendet',
  reasonModelUnavailable: 'Kein GM-Modell verfügbar; verbinde dich erneut oder korrigiere die Konfiguration',
  reasonUnsupported: 'Gespeichertes Routing wird von diesem Server nicht unterstützt',
}

const ru: GmRoutingCopy = {
  title: 'Источник GM', serverMode: 'GM сервера', serverModeHint: 'Все генерации GM выполняются моделью, настроенной на сервере.',
  userMode: 'user GM (это место)', userModeHint: 'Задачи приходят в браузер GM: генерирует ваша локальная модель или ваш API-ключ; на сервер уходят только результаты.',
  executorLabel: 'Заметка исполнителя (необяз.)', executorLabelHint: 'Показывается на карточке, напр. «5070Ti · Qwen».',
  followServer: 'Откат к модели сервера',
  followServerHint: 'При отключении или ошибке исполнителя игру продолжит основная модель сервера.',
  save: 'Сохранить', cancel: 'Отмена', reload: 'Обновить', loading: 'Загрузка…',
  error: 'Не удалось загрузить или сохранить маршрутизацию GM. Обновите и повторите.',
  stale: 'Настройки изменены в другом сеансе. Обновите и повторите.',
  configure: 'Настроить', effectiveTitle: 'Текущий GM',
  effectiveServer: 'Модель сервера', effectiveUser: 'user GM (ваш браузер)', effectiveClient: 'исполнитель в браузере',
  online: 'онлайн', offline: 'офлайн',
  offlineHint: 'Вы офлайн: игру ведёт GM сервера.',
  applicationModel: 'Главная модель сервера', serverFallbackReady: 'Резерв сервера включён', serverFallbackOff: 'Резерв сервера выключен',
  unavailable: 'Недоступно',
  executorTitle: 'Исполнитель GM (этот браузер)',
  executorIntro: 'Пока страница открыта, задачи приходят сюда; модель работает на вашей машине. Настройки хранятся только в этом браузере.',
  executorEnabled: 'Автовыполнение моей моделью',
  executorBaseUrl: 'OpenAI-совместимый эндпоинт', executorModel: 'Модель повествования',
  executorCheckModel: 'Модель проверок (необяз.)', executorCheckModelHint: 'Локальная маленькая модель для проверок; пусто = как повествование.',
  executorApiKey: 'API-ключ (необяз.)', executorApiKeyHint: 'Только для облачных API. Хранится в этом браузере, на игровой сервер не отправляется.',
  executorCorsHint: 'Локальному инференсу нужен CORS: Ollama → OLLAMA_ORIGINS=*; LM Studio → включить CORS в настройках сервера.',
  executorSave: 'Сохранить исполнителя', executorReady: 'Исполнитель готов', executorOff: 'Исполнитель выключен (вручную)',
  executorTest: 'Проверить', executorTestOk: 'Исполнитель доступен',
  manualTitle: 'Задача GM', manualIntro: 'Выполните промпт в любом инструменте и вставьте результат.',
  manualPromptLabel: 'Промпт', manualCopy: 'Скопировать промпт', manualResultLabel: 'Результат', manualSubmit: 'Отправить результат',
  manualReportError: 'Сообщить об ошибке', manualPlaceholder: 'Вставьте вывод модели сюда…',
  taskRunning: 'Ваша модель генерирует…',
  taskKindNarrative: 'Повествование', taskKindCheck: 'Проверка', taskKindOther: 'Задача GM',
  reasonGmOffline: 'user GM офлайн — используется модель сервера',
  reasonModelUnavailable: 'Нет доступной модели GM; переподключитесь или исправьте настройки',
  reasonUnsupported: 'Сохранённая маршрутизация не поддерживается сервером',
}

export const gmRoutingCopy: Record<AppLocale, GmRoutingCopy> = {
  en, 'zh-CN': zh, ja, de, ru,
}

/** 运行时 reason 码 → 用户可读说明。 */
export function gmRoutingReason(copy: GmRoutingCopy, reason: string): string {
  if (!reason) return ''
  if (reason === 'gm_offline') return copy.reasonGmOffline
  if (reason === 'model_unavailable') return copy.reasonModelUnavailable
  if (reason === 'unsupported_settings') return copy.reasonUnsupported
  return copy.unavailable
}

/** 任务类型 → 展示名。 */
export function gmTaskKindLabel(copy: GmRoutingCopy, kind: string): string {
  if (kind === 'check') return copy.taskKindCheck
  if (kind === 'narrative') return copy.taskKindNarrative
  return copy.taskKindOther
}
