# CLAUDE.md — 開発の引き継ぎ（新しいチャットで最初に読む）

PDF1: SumatraPDF の代わりに使う、Windows 11 用の個人用 PDF ビューア兼ページ編集アプリ（Python 3.11+ / PySide6 / PyMuPDF）。
使い方は [README.md](README.md)、経緯と次の予定は [ROADMAP.md](ROADMAP.md)。

## 現在の状況（2026-12-01）

- v0.18.0: **「+」タブ・PDF 新規作成・ページ集め**。タブバー右の `DropTabBar.plus` → `MainWindow.open_home_tab`（`StartPage` をもう1つ作って `self._homes[1:]` に持つ。ファイルを開くと `_drop_home_tab`）。
  `new_pdf` → `NewPdfDialog` → `PdfDocument.blank`。ページ集めは `collect_tab.CollectTab`（列 `CollectColumn` = 1つの `PdfDocument`、`PageList` が独自のドラッグ。
  ドラッグ元は `PageList.drag_source`、Ctrl = コピー）。元の場所の表示は `PdfDocument.origins` / `page_origin`。`all_tabs()` は `DocumentTab` だけ返す（ホーム・ページ集めは含まない。ページ集めは `collect_tabs()`）。
  テスト gui32。**実機のマウスドラッグ・「+」の見た目は未確認**

- v0.19.1: ウィンドウの最小幅を約 520 px に（画面分割で狭くできなかった）。長い説明文は `elided.ElidedLabel`（最小幅 0）か `setWordWrap(True)` にする。**1行の長い QLabel を置くとウィンドウ全体の最小幅が広がる**（隠れた QStackedWidget のページも数に入る）。テスト gui34 が 600 px 未満を確認

- v0.20.0: **テキストボックスのフォント・その場で書く**。見た目（AP）は `annot_text.apply_appearance` が自分で描く
  （一時文書に文字を書き → 使った文字だけ埋め込み → 物を `_copy_object` で写す。**元の文書にページを足したり消したりしない**:
  ほかの Page オブジェクトが使えなくなる）。設定は注釈の `/PDF1Text`（JSON）。`AnnotSpec` に font / align / valign / halo / text_bg。
  変更は `doc.edit_text(key, **changes)`（ファイルにあった自作のものは隠して n キーに置き換え、新しいキーを返す）。
  入力欄は `text_editor.InlineTextEditor`（`PageView.begin_text_edit` → `textEditFinished` → `DocumentTab._on_text_done`）。
  ツールウィンドウの欄は `text_controls.TextStyleControls`（`MainWindow._set_text_style`: 入力中 → 選択中 → 次の設定）。
  注釈を書いたら `DocumentTab.annotPlaced` で掌ツールへ（`PLACE_ONCE_KINDS`）。レーザーは `PageView._laser_alpha` で線ごとに消える。
  テスト test_annot_text・gui35。**実機での入力（日本語入力・フォーカス）は未確認**

- v0.21.0: **スタンプの見た目の修正**。`pdf_set_annot_stamp_image` は AP/N を描く命令のない辞書で残し、MuPDF 以外では消える
  → `annots.fix_stamp_appearance` で画像を描くフォーム XObject に置き換え（作成時と `build()` で全ページ）。
  角のつまみは Shift で縦横比を保つ（`PageView._keep_ratio`、mouseMove で位置を直す）。スタンプに正円・文字/日付の大きさ（`size` / `date_size` %）。
  テスト test_stamp_appearance（QtPdf = PDFium で描いて確認）・gui36

- v0.22.0: **仮想デスクトップごとの振り分け・ツールバーの押された表示**。起動時に `single_instance.route_files` が行き先を決める
  （`vdesktop.app_window_pids` = 目印 `PDF1.MainWindow` の付いた窓のうち今のデスクトップにあるものの PID、手前から →
  `pdf-viewer-<user>-<pid>` に送る。なければ共通名の primary が生きていれば NEW_WINDOW = このプロセスが `--new-window` 扱い、いなければ PRIMARY）。
  どのプロセスも PID つきの名前で待ち受け（`InstanceServer(primary=)`）、空の接続は確認だけで無視。目印は `MainWindow.showEvent` で付ける。
  押された表示は `theme.checked_css`（`QToolButton:checked`。角丸のスタイルシートで標準の見た目が消えるため）。
  幅に合わせる・ページ全体・実寸は checkable で `_sync_zoom_checks`。テスト gui37。
  v0.22.1: 数のプルダウン（太さ・サイズ等）は**大きい順に並べる**（Qt はホイール上・↑で1つ上の項目へ動くため）。選ぶときは `text_controls.select_nearest`（番号で選ばない）。**実機の仮想デスクトップ切り替えは未確認**

- v0.23.0: 印刷画面の「詳細設定...」= **ドライバー自身の設定画面**（`printer_driver.edit` = DocumentProperties）。
  Qt に DEVMODE を渡す公開 API がないため、`printer_driver.with_settings` で QPrinter を作る一瞬だけ
  ユーザーの既定（PRINTER_INFO_9）を差し替えてすぐ戻す（Qt は setPrinterName 時に読み込んで写しを持つ）。
  プリンターごとに `print_devmodes`（base64）。テスト gui38（`os._exit` だと終了時に落ちるので `sys.exit`）。実機の Brother MFC-J7210CDW で画面・印刷結果とも確認済み（2026-12-04）

- v0.24.0: **ページのタグ**。保存先はページの `/PieceInfo/PDF1/Private/Tags`（JSON 配列・ASCII エスケープ、`page_tags.py`）。
  `insert_pdf` では引き継がれないので `build()` の `_write_tags` で毎回書く。モデルは `PdfDocument.tags`
  = 変えたページだけ `(src, index) -> タプル`（状態の 7 番目。複製したページは同じキーなのでタグも共有＝注釈と同じ）。
  サイドバーのタブは**名前で**記録（設定 `sidebar_page`、`MainWindow._restore_sidebar_page`。旧 `sidebar_tab` の番号も読む）。
  v0.24.1: タブを閉じるときは `close_document` で表示・一覧・検索を文書から切り離してから閉じる（待っていた描画が閉じた文書を読んで IndexError になっていた）
- v0.25.0: **色タグ**（文字のタグの画面と「タグ」タブは廃止。文字のタグはファイルには残す）。色タグ = "#RRGGBB" のタグ。
  色の一覧は設定 `tag_colors`（全文書共通。`MainWindow._set_tag_colors` → 各タブの `set_tag_colors`）。並べるのは設定の色＋文書で使っている色。
  「ページ」タブ = `tab.pages_box`（`color_tags.ColorFilterBar` ＋ `thumbs`）。絞り込みは `thumbs.setRowHidden`（`apply_color_filter`。
  モデルを作り直すと QListView は隠した行を忘れるので `thumb_model.modelReset` で掛け直す）。
  サムネイル: `ThumbnailDelegate.image_rect / hover_rects`（描画と当たり判定で共通）、サイドバーだけ左に `GUTTER`、マウスを乗せると色の丸
  （`ThumbnailView._hover_row`・`colorToggled`）。詳細ビューの列 "colors"（DecorationRole に丸の絵）。
  メニューは `color_tags.exec_menu` を通す（**PySide6 は `QMenu.exec` をテストで差し替えられない**ので、これを差し替える）。
  テスト test_page_tags・gui39_color_tags。**実機のマウスを乗せたときの見た目・クリックは未確認**

- v0.25.1: **選択枠 = 線の中心**（Illustrator と同じ）。`page_annots` の `box`（図形の範囲）と `pad`（box → 注釈の位置の差。四角・円は /RD、ペンは点の範囲）。viewer の枠・つまみ・回すつまみは `_box_rect`、大きさを変えたら新しい枠 + pad を送る。テスト test_annot_box・gui40

- v0.25.2: **画像を開くと落ちていた**のを修正。MuPDF は画像を `filetype="pdf"` で渡すと「修復」して中身のないページを作り、
  その xref に触ると access violation（Python で捕まえられない）。→ `load_pdf` は先頭 1KB に `%PDF` がなければ `EditError`。
  `open_file` は画像なら `_open_image`（`from_images([p], "image")`、未保存。`doc.suggested_path` = 画像の場所の .pdf をタブ名・保存先の初期値に）。テスト gui41

- v0.25.3: **開き直しは開いている内容を優先**。`route_files` は先に `_send_to_holders`（全デスクトップの窓に `_ask_open` = `?["パス"]\n` を送り、
  `InstanceServer.has_file` = `MainWindow.has_open_file` が `[true/false]\n` で答える）→ 開いている窓へ渡し、残りを `files` に書き戻す。
  `_find_tab` は `_same_file_key`（realpath + normcase）。テスト gui42。**実機で別デスクトップの窓へ切り替わる様子は未確認**

過去の状況は `docs/history.md` を参照（必要なときだけ読む）。

## 配布

- 配布: バージョンは `pdfviewer/__init__.py` の `__version__` が唯一の元（exe の版情報・zip 名・Inno の版はここから）。
  修正のたびに上げて CHANGELOG.md に書き、`package.bat` で `dist\release\PDF1-版-win64.zip` を作る。
  他 PC へは zip の `install.bat`（`installer\` 内。ユーザー単位・管理者不要・上書き更新）。`installer\pdf1.iss` は任意（Inno Setup 6 があれば setup.exe）
  注意: `.bat` は CRLF で保存、`.ps1` / `.iss` は BOM 付き UTF-8（Write ツールで作ると崩れる）


## 守ること（ユーザーの指示）

- 作業は `C:\Users\kentn\myApp\k_pdf-viewer` の中だけで行う。**SumatraPDF の設定ファイルには触らない**
  （スタートメニュー・レジストリへの書き込みは、ユーザーがアプリの設定画面のボタンを押したときだけ行う作り）
- ユーザーとのやり取りは日本語。段階ごとに作って動作確認してから次へ。コードはモジュールに分ける
- 何かが失敗したら、直す前にエラー内容と原因を報告する
- テスト中にダイアログをユーザーの画面に出さない（下の「テスト」を参照。過去に一度出してしまった）
- UI の文言は分かりやすい日本語（専門用語を避ける）。新しい機能にはアイコンを付ける（icons.py）

## 設計の要点

**編集モデル（document.py の `PdfDocument`、UI 非依存）**
- ページは `PageRef(src, index, rot)` のリスト。`src` はメモリ上に開いたソース文書（`Source(path, doc, password, ...)`）の番号
- 元に戻す用の状態は `_state()` のタプル: `(pages, toc, forms, annots, meta, links_edit)`。
  変更は必ず `_apply(desc, new_pages=None, toc=_KEEP, forms=None, annots=None, meta=_KEEP, links=_KEEP)` を通す
- 注釈: `annots` は `{キー: AnnotSpec または変更内容}`。`n…` はこのアプリで追加したもの、`x…` は元からあるもの
  （annots.py の `AnnotSpec` は frozen dataclass。`moved()` / `resized()`）
- リンク: `links_edit = (追加, 削除)`。`doc.links(i)` が元のリンクと合成して返す（追加分は `_target=(src, index)` を持つ）
- ページの中身を作り替える編集は `_transform(idx, fn, desc)`（部分文書を作って fn(page, i) を適用し、新しいソースとして差し替え）。
  白黒・フラット化・トリミング・ページ番号・透かし・文字/画像の書き込みが使う
- 保存は `build()` で組み立て（しおり・ページラベル・メタデータ・注釈の削除・リンクを反映）、`_write` で一時ファイル経由で置き換え
- ほかの文書から: `insert_from(other, rows, at, replace=None)` / `insert_pdf_bytes(data, at, replace=None)`（別プロセスから）
- 詳細ビュー用の情報は `page_details(i)`（ソースのページ・版ごとにキャッシュ）

**座標**
- 表示座標 = `page.rect` の座標系（回転後）。注釈・文字の API は回転前の座標 → `rect * page.derotation_matrix`（normalize）
- 文字・画像を書くときは `rotate=page.rotation`。`insert_link` は回転前、`get_links` は回転後の座標
- 表示上の回転は `page.rotation`（ソース）と `PageRef.rot`（このアプリで回したもの）の合計

**画面**
- `DocumentTab`: サイドバー（サムネイル・しおり・検索・フォーム・注釈）＋ 中央の `QStackedWidget`
  （ページ表示 `PageView` / 一覧 `PageGridView` / 詳細 `PageDetailsView`）。3つの選択は `_mirror()` で連動し、
  既存のページ操作はサイドバーの `thumbs.selected_rows()` を見る
- 編集後の再描画は `_after_edit(select, focus)`、注釈だけなら `_after_annot(key)`。モデルの更新は `_refresh_models()`
- `ThumbnailView` のドラッグ: 同じプロセス内は MIME `application/x-pdfviewer-pages`（行番号）、
  別プロセスへは `application/x-pdfviewer-pdf`（`PagesMime` がドロップされたときだけ PDF を作る）。
  ページの真ん中＝差し替え、間＝挿入、Shift＝移動（別プロセスへの移動はドラッグ元が `pagesDraggedOut` で削除）
- 分割表示: `DocumentTab.views`（1〜2個の `PageView`、`view_split` という QSplitter に並ぶ）。
  views[1] は別のタブの文書も出せる（`_linked`。その表示は相手のタブの `foreign_views` にも登録される）。
  `tab.active_view` = 最後にクリックした方、`tab.view` = このタブの文書を出している操作対象（タブ内の編集はこちら）、
  `tab.edit_tab()` = active_view の文書のタブ（主ウィンドウの 元に戻す・保存 はここ。表示の操作は active_view）。
  ページ表示からの注釈などの依頼は `_route` で文書の持ち主のタブへ（`_event_view` に依頼元の表示）。
  この文書を表示している全部の表示は `_own_views()`、それに効かせる処理は `_each_view(fn)`。
  2つ目は初めて分割したときに作り、`viewAdded` で主ウィンドウが `_wire_view` と設定の反映をする。
  スクロール連動は `_sync_from`（`_position()` のページ＋割合を、ずれ `_sync_offset` を足して相手に `_restore_position`）
- タブ見出しのドラッグ: `DropTabBar` がタブバーから上下に離れたのを見て `MainWindow.drag_tab` で QDrag（MIME
  `application/x-pdfviewer-tab` = `tab.drag_key`）。ページの上に落とすと分割の片側、どこにも受け取られずウィンドウの外なら
  `move_tab_to_new_window(tab, pos)`。未保存なら `save_copy_as` で一時ファイルを作り、`--carry=一時ファイル --as=元のパス
  --page= --pos=` で起動 → 新しいプロセスの `open_carried` が読んで一時ファイルを消す（main.py の `option_values`）
- ビューア: ツールは `TEXT_TOOLS` / `DRAW_TOOLS`（`CONTENT_TOOLS` を含む）。描画キャッシュのキーに `doc.page_version(i)` を含む
- 主ウィンドウ: アクションは `self._act(text, slot, shortcut, theme_icon, icon_text)` で `self.a_*` に作る。
  ショートカットのカスタマイズ・コマンドパレットは `a_*` から自動で拾う。ツールバーに置けるものは `_build_registry` に、
  アイコンは `_assign_icons` の対応表に追加し、icons.py の `make(name, color)` に描画を足す（`elif n == "quit":` の前）
- 設定: settings.py の既定値に追加してから使う。保存先は `%APPDATA%\pdf-viewer\settings.json`
  （アプリ名を変えても引き継ぐためフォルダ名は変えない）。テストでは環境変数 `PDFVIEWER_SETTINGS_DIR` で差し替え
- `--new-window` で起動したものは `win.primary = False`（前回のタブを開かず、セッションも記録しない）
- アプリ名は `pdfviewer/__init__.py` の `APP_NAME` と `pdfviewer.spec` の `name`。アイコンは theme.py の `_draw_icon`、
  変えたら `tools/make_icon.py` で `assets/app.ico` を作り直す

## テスト

- 編集モデル: `tests/test_*.py`（それぞれ単独で `.venv\Scripts\python tests\test_xxx.py`）。まとめて `tests\run_tests.bat`
- 画面: `tests/gui/gui*.py` を `QT_QPA_PLATFORM=offscreen` で実行（OK / NG を表示）。新しい段階では同じ形で追加する
  - ダイアログ（QMessageBox・QFileDialog・QInputDialog・各ダイアログの exec）はすべて差し替える
  - テスト用の PDF は一時フォルダに作り、開くときはバイトで読む（ファイルをつかんだままにしない）
  - offscreen の制限: テーマのアイコン・フォントがない、フォーカスのシグナルや `QTest.mouseMove` が効かない
    → マウスは `QApplication.sendEvent` で `QMouseEvent` を送る。終了時に落ちることがあるので最後は `os._exit(0)`
    （gui12〜15 は全項目 OK のあとに終了時のクラッシュで終了コードが 0 以外になることがある。結果には影響しない）
  - ドロップは `sendEvent` で Drop だけ送っても届かない。先に `QDragEnterEvent` を送る
  - 出力を数えるときは `python -u`（`os._exit` で終わるのでバッファが捨てられることがある）
- 前回の結果: 編集モデル 8本すべて合格、画面 gui11 10/10・gui12 23/23・gui13 32/32・gui14 36/36・gui15 35/35

## 作業のこつ

- Git Bash のヒアドキュメントではバックスラッシュが崩れることがある。パッチ用の Python スクリプトは Write ツールで書いて実行する
- exe を作り直す前に、PDF1.exe が起動していないか確認する（ファイルがつかまれてビルドが失敗する）
- 大きな変更は「モデル → モデルのテスト → 画面のつなぎ込み → 画面のテスト → README / ROADMAP → exe 作り直し」の順
