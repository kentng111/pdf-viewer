# pdf-viewer 経過メモ（CLAUDE.md から移したもの）

日付つきの過去の状況。必要なときだけ読む。

## 以前の状況（2026-11-24）

- v0.17.0: **ページのコピー＆貼り付け**（`DocumentTab.copy_pages` / `paste_pages`。クリップボードに MIME `PAGES_CLIP_MIME` で PDF データ。左のページ一覧に焦点があるときだけ
  `MainWindow._copy` / `_paste_annot` がこちらへ）と **自動更新**（`updater.py` = GitHub Releases の最新版を調べて zip を取り、`swap.ps1` が終了を待って robocopy で入れ替えて再起動。
  `update_dialog.py`、設定 `update_repo` / `update_auto`、ヘルプ →「更新を確認...」）。テスト gui31。**実機（実際の GitHub リリースでの更新・マウス/キー操作）は未確認**

- v0.16.0: **回した注釈のリサイズ・線の種類・矢印サイズ・透明度・蛍光色**。`AnnotSpec.dash`（`annots.DASH_STYLES` の番号。`dash_array` で整数の破線指定にする。
  PyMuPDF の `set_border(dashes=)` は整数だけ効く）、`head`（矢印の先の標準比。≠1 のとき `_custom_line_ends` が AP ストリームを自前で書く。MuPDF 標準は長さ 8.8×太さ・半幅 4.5×太さ）。
  ペンも `ANGLE_KINDS`（points は回す前、描くとき回す）。`page_annots` の `corners`（回した枠の四隅・表示座標）を viewer の `_corner_points` が使い、
  `annotRotResizeRequested` → `DocumentTab._on_annot_rot_resize` → `doc.resize_rotated`（`AnnotSpec.resized_rotated`）。
  新しく描く図形の既定は設定 `annot_opacity` / `annot_dash` / `annot_head` → `MainWindow._draw_extras` → `DocumentTab.draw_extras`。
  `HIGHLIGHTER_SWATCHES` は色と透明度をいっしょに設定。編集ダイアログの「透明度」は 100−不透明度。テスト gui30。**実機の見た目・マウス操作は未確認**

- v0.15.0: **注釈の回転とコピー＆貼り付け（同じ位置）**。`AnnotSpec.angle`（四角・円・スタンプは枠 rect を回さず角度で持つ。`ANGLE_KINDS`）と
  `rotated(deg, pivot)`（線・矢印・ペン・距離・面積は点を回す）。`annots.create` は角度付きの四角・円を Polygon 注釈、スタンプは回した PNG で作る。
  回せる種類は `annots.ROTATABLE`（`page_annots` の `rotatable` / `angle`）。viewer は選択枠の上の丸いつまみ（`_rotate_geom` / `_rot_drag` / `_rot_delta`、
  Shift = 15° 刻み）→ `annotRotateRequested` → `DocumentTab._on_annot_rotate` → `doc.rotate_annot`。角度付きは大きさ変更のつまみなし
  - コピー: Ctrl+C（注釈を選んでいてテキスト選択がないとき）→ `DocumentTab.copy_annot` → `annots.CLIP`（アプリ内のコピー置き場）。
    Ctrl+V = `a_paste_annot` → `DocumentTab.paste_annot` → `doc.paste_annots`（src / index だけ置き先に付け替え、座標はそのまま）。同じページだけ 12pt ずつずらす
  - テスト gui29。**実機でのマウス操作（つまみのドラッグ・見た目）は未確認**

## 以前の状況（2026-11-19）

- v0.14.0: **距離・面積は注釈**（`AnnotSpec.kind` = `measure` / `measure_area`、`points` に全点、`scale` に mm/pt）。`annots.create` が PDF の
  PolyLine / Polygon 注釈を、`annots.create_label` が結果の文字の札（FreeText 注釈）を作る。札の xref は `doc._aux_xref[key]` で持ち、`_sync_annots` が
  線と一緒に作り直し・削除し、`page_annots` は札を一覧に出さない。計算は `measure_calc.py`（UI 非依存）。
  `Measurements`（measure.py）は縮尺と測っている途中の点だけ持つ（測り終えると `annotRequested("measure"/"measure_area")`）
  - 注釈ツールは別ウィンドウ `annot_tools.AnnotToolWindow`（`MainWindow.annot_toolbar`。設定 `annot_toolbar` = 表示、`annot_tools_pos` = 位置）。
    旧「2段目の注釈ツールバー」は廃止。×で閉じたら `_on_tools_closed` が設定をオフにする（アプリ終了時は `_closing` で除く）
  - 線・矢印は2クリック（`viewer._line_pending`。始点クリック → 終点クリック、Esc で取消、ドラッグも可）
  - Ctrl+ドラッグ複製: ビューアの `annotCopyRequested` → `DocumentTab._on_annot_copy` → `doc.duplicate_annot`（n… の注釈だけ）
  - Shift: 線・矢印・距離は 15°（`measure_calc.snap_angle`）、四角・円は正方形（`square_corner`）。viewer の `_constrain` / `_snap_end`
  - レーザー: ツール `laser`（viewer の `_laser_*`。1本の `QPainterPath` を太さ違いの層で重ねて描く＝折れ点で濃くならない）。
    色 `laser_tool_color`・時間 `laser_seconds` は注釈の色・プレゼンの `laser_color` とは別。R = 表示を反時計回り、Shift+R = 時計回り
  - テスト gui28。**実機の画面（マウス操作・ツールウィンドウの見た目・レーザーの見た目）は未確認**。gui18 / test_phase13_sign は pyHanko の証明書の問題で元から失敗
- 注意: `doc.annots` の並びは `_apply` で文字列順に並べ直されるので、作った順が欲しいときはキーの数字で並べる（n10 < n2 になる）

## 以前の状況（2026-11-18）

- v0.13.0: **計測**（`pdfviewer/measure.py`、PageView の `meas` / ツール `measure`・`measure_area` / 計測メニュー）。点はページ座標（pt）で持ち、
  縮尺は `mm_per_pt`（文書ごとに設定 `measure_scales` へ保存、`MainWindow._store_measure_scale`）。PDF には書き込まない。テスト gui26。
  **起動が遅い原因**は詳細ビューの `QHeaderView.restoreState`（並べ替えで全ページの文字抽出）だった → `PageDetailsView.restore_header_state` は
  表示されるまで保留（`_pending_state`）にした。詳細ビューの列を見るテストは `_apply_pending_state()` を先に呼ぶ。実機（exe・マウス操作）の確認はまだ

## 以前の状況（2026-11-15）

- 第2〜12段階と「表示方法の追加とアプリ化」まで完了。exe は `dist\PDF1\PDF1.exe`（`build.bat` で作り直す）
- 第13段階の途中: **V15 分割表示は完了**。追加で「分割の片側に別の PDF」「タブを外へドラッグして新しいウィンドウ」も完了
  （exe も作り直し済み。実際の画面での確認はまだ。特にタブのドラッグは自動テストではドラッグ開始の判定と
  移す処理だけ確認していて、マウスで本当にドラッグする操作は未確認）。
  T07 OCR も完了（`pdfviewer/ocr.py`、`document.ocr()`、ページ メニュー。PyMuPDF 内蔵の Tesseract + 同梱の `vendor\tesseract\tessdata`。
  回転したページは表示座標のまま `insert_text(render_mode=3)` で書けば合う。画面の実機確認と exe の作り直しはまだ）。
  G05 電子署名も完了（`pdfviewer/sign.py`・`sign_dialog.py`、ファイル メニュー。pyHanko。自己署名の作成＋.pfx を選んで署名、署名の確認）。
  第13段階はすべて完了。残りは exe の作り直し（pyHanko 同梱は `pdfviewer.spec` に追加したが未ビルド・未確認）と実機の画面確認
- v0.8.0: エクスプローラーのサムネイル（1ページ目 + 右下にページ数）を追加。`shellthumb\PdfThumb.cs`（C#、.NET Framework 付属の csc で
  `shellthumb\build.bat` → `assets\PdfThumb.dll`。`build.bat` が呼ぶ）が IThumbnailProvider。PDF の描画はせず
  `PDF1.exe --thumbnail 入力 出力.png 大きさ`（main.py の先頭で PySide6 を読む前に分岐 → `pdfviewer/thumb_cli.py`）を呼び、
  バッジだけ DLL が描く。登録は `file_assoc.register_thumbnail()`（HKCU の CLSID と PdfViewer.Document\ShellEx。設定画面の
  「登録し直す」で一緒に行う）。DLL と登録の単体確認・exe 経由の確認は済み。**実際のエクスプローラー上の表示は未確認**
  （ユーザーが「登録し直す」を押す必要がある）
- v0.11.0: ツールバーに `annot_toolbar`（`a_annot_toolbar`、注釈ツールバーの表示切替）。設定 `annot_toolbar` の初期値は False。
  保存済みの設定は `_annot_toolbar_once()` で一度だけオフ + ボタン追加（`annot_tb_migrated`）。テスト gui25
- v0.10.0: ツールバーに `theme_toggle`（`MainWindow.toggle_theme`、icons の `theme_toggle`）。ツールバーのカスタマイズのドラッグは
  `QListView.setMovement(Static)` が dragEnabled / viewport.acceptDrops を無効にするので、ドラッグの設定はその後に行う（toolbar.py）。
  ドラッグの中身は `"strip:行"` / `"avail:行"`（`e.source()` に頼らない）。テスト `tests/gui/gui24_toolbar_drag.py`。
  **本物のマウスでのドラッグは未確認**（offscreen では OLE のドラッグ自体が動かない。開始の条件と drop の処理だけ確認）
- v0.9.1: 配色は `theme.base_palette(dark)` で自前に全部決める（`style().standardPalette()` は古い灰色 #d4d0c8 で、ダークにもならないので使わない）。設定画面に「適用」（`SettingsDialog.applied`）
- v0.9.0: テーマ色は設定 `accent_color`（既定 #52db2c、設定画面の「テーマ色」）。`theme.set_accent()` / `apply_accent()`（パレットの Highlight など）。
  アイコンの色は別（`theme.ICON_COLOR` #2a8a0f 固定）。ライトのときメニュー・ツールバー・下のバーは `full_stylesheet()` で白。
  タイトルバーは `theme.apply_titlebar()`（DWM の caption/text color。Windows 11 のみ。アプリ全体の Show イベントで付ける）。
  設定は成功することまで確認したが、**実際のウィンドウでの見た目は未確認**（offscreen では出ない）。テストは `tests/gui/gui23_theme_color.py`
- 未確認: 別に起動した2つのウィンドウ間を、実際にマウスでページをドラッグする操作
  （自動テストでは PDF データの受け渡し部分のみ確認。最初に一度ユーザーに試してもらうとよい）
- ユーザーの次の作業: 設定 → Windows との連携で「プログラムから開く」を登録し直す（exe 名が変わったため）、
  必要ならスタートメニューに追加 → タスクバーにピン留め
