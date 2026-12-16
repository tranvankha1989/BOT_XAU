# Dự án: Kronos MT5 Scalping Bot

Bot scalping vàng **XAUUSDm** (Exness, hiện chạy tài khoản DEMO) trên MetaTrader5: giao diện Tkinter + mô hình AI Kronos (PyTorch).
File chính: `mt5_scalping_bot.py` (~12.000 dòng). Nhánh làm việc: `dev` (nhánh chính: `master`).
**GIAO DỊCH TIỀN THẬT: mọi thay đổi phải thận trọng.** Hai profile `XAUUSD` / `BTCUSD`: `pk`, `ctx = self.profile_ctx[pk]`,
Magic riêng lấy bằng `self._get_profile_magic_number(pk)`.
Đọc thêm: `HANDOFF.md` (trạng thái hiện tại, việc đang chạy, hàng đợi), `AUDIT.md` (danh sách lỗi A01…A44 và trạng thái xử lý).

## Vai trò và cách làm việc
- **CLAUDE (-C)**: sửa code, chạy test mock, VÀ (từ 14/11/2026, người dùng ủy quyền) tự chạy backtest chỉ-đọc/replay, tự phân tích và tự quyết sửa khi có bằng chứng.
  **GEMINI (-G)**: chỉ chạy script/backtest/thống kê; CẤM sửa `.py`, không commit. Không chạy 2 backtest song song (tranh CPU, Kernel-Power 41).
- Cập nhật 15/11/2026 (thay thế phần "tự quyết luật giao dịch" bên dưới): Claude ĐƯỢC tự sửa code không đổi luật giao dịch (lỗi, log chẩn đoán, hiển thị UI, test, docs)
  và tự chạy chẩn đoán/backtest/replay chỉ-đọc, đọc log hoạt động. Với thay đổi ĐỔI LUẬT GIAO DỊCH (điều kiện vào/hủy/thoát lệnh, SL/TP, lot, giờ cấm, ngưỡng, mặc định cấu hình):
  Claude chỉ ĐỀ XUẤT phương án (bằng chứng, diff dự kiến, rủi ro, điều chưa chắc chắn), CHỜ người dùng xác nhận rồi mới sửa.
- Ủy quyền 14/11/2026 (cũ): người dùng không rành code, để Claude tự quyết thay đổi có lợi cho app, kể cả luật giao dịch, với điều kiện: có bằng chứng
  từ nhiều đoạn dữ liệu (không dựa 1 đoạn), thay đổi nhỏ và đặt được bằng cấu hình, test đạt, commit riêng, và báo rõ điều chưa chắc chắn.
  VẪN CẦN hỏi: chạy bot thật/`demo_check.py`, chuyển sang tài khoản thật, tăng lot, đụng license/updater/token.
- Mỗi lúc chỉ MỘT agent được sửa file; mỗi lần giao MỘT việc. Người dùng nói tiếng Việt và muốn tiết kiệm token:
  trả lời ngắn, Grep rồi Read đúng đoạn, không đọc cả file 12.000 dòng.
- Khi báo cáo: nêu hàm đã sửa, git diff --stat, kết quả test, và NÊU RÕ điểm chưa chắc chắn (phần nào là suy luận, chưa kiểm chứng).
- Trả lời thắc mắc của người dùng (vì sao bot vào/không vào lệnh, vì sao lỗi...; yêu cầu 20/11): câu đầu là kết luận, rồi giải thích
  bằng lời thường theo từng bước (bot làm gì, vì sao, chuyện gì đã xảy ra, điều gì gây hiểu nhầm). KHÔNG liệt kê giá/công thức bắt người dùng
  đối chiếu biểu đồ; tối đa 1-2 con số nói bằng lời ("thiếu khoảng 17 cent"); số liệu chi tiết chỉ đưa khi được hỏi thêm.

## Quy tắc code
- Sửa tối thiểu (minimal diff). Không refactor, đổi tên, định dạng lại code không liên quan.
- Giữ phong cách hiện có: comment và log tiếng Việt, log có emoji. `mt5_scalping_bot.py` dùng line ending CRLF: khi sửa bằng script phải giữ CRLF.
- Mọi lời gọi `mt5.*` nằm trong `with self._mt5_lock:` (RLock).
- Luồng nền KHÔNG gọi Tk trực tiếp (`root.after`, `*_var.get()`, `.config`, `winfo_*`): Tk bắt luồng nền chờ luồng giao diện, nếu đang giữ
  `_mt5_lock` thì treo app vĩnh viễn (24/11). Dùng `self._ui_after` / `self.log` (luồng nền chỉ bỏ vào `_ui_call_queue`, `_ui_queue_pump` chạy).
  Treo >= 15 giây: `_ui_freeze_watchdog_loop` ghi ngăn xếp mọi luồng vào `app_error.log` (dòng `[UI_WATCHDOG]`).
- Không dùng `mt5.positions_get()` không có symbol; không lọc lệnh chỉ theo symbol. Dùng `_get_bot_positions` hoặc `_positions_get_checked`
  (kết quả None kèm `last_error()[0] == 1` nghĩa là danh sách rỗng, không phải lỗi; `_get_bot_positions` trả [] cả khi lỗi đọc).
- Luôn lọc theo Magic Number của profile; với deals tra magic của position gốc qua `_resolve_position_magic`. Không đụng lệnh tay (magic khác); ngoại lệ duy nhất: tab LỆNH TAY (bật thì chỉ dời SL lệnh Magic = 0 về BE+, `_manual_be_step`).
- Không retry lệnh MỞ MỚI khi gặp TIMEOUT/CONNECTION/None: kiểm tra lại positions để chống mở đúp lệnh.
- `d.time` / `pos.time` / `tick.time` của MT5 là giờ SERVER, không phải UTC; log bot ghi giờ VN (UTC+7). Cẩn thận khi so với `time.time()`.
- Bot thật giữ giới hạn luồng PyTorch `min(4, cpu//2)` (máy từng bị Kernel-Power 41). Chỉ công cụ backtest được ghi đè (`--threads`).
- Thêm log chẩn đoán thì phải giới hạn tần suất và bọc `try/except`, không đổi điều kiện vào/hủy lệnh.
- Sửa file bằng script qua Bash heredoc: ký tự `\` có thể bị mất (`"\\n"` thành xuống dòng thật, `\t` thành tab).
  Tạo `\` bằng `bytes([92])`/`chr(92)` hoặc dùng `/`, rồi `py_compile` và kiểm tra nội dung chuỗi.

## Thêm thông số cấu hình mới (bắt buộc đủ 6 bước)
1. Khóa mặc định trong `DEFAULT_PROFILE_SETTINGS` cho CẢ `XAUUSD` và `BTCUSD` (tính năng mới đổi luật: mặc định TẮT).
2. Ô giao diện (`tk.BooleanVar` + `_add_checkbutton`, hoặc `_add_labeled_entry` / `_add_labeled_combo`) trong đúng Mục.
3. Thêm vào `_get_settings_vars_map` (thiếu thì không lưu/nạp được).
4. Mục giải thích trong `PARAM_HELP_GUIDE` (`title`, `what_is_it`, `how_to_set`) và truyền `help_key=` để có nút (?).
5. Thêm khóa vào danh sách nút "Khôi phục mặc định" của Mục tương ứng (`reset_section_settings`, dict `1:`..`5:`).
6. Nếu là thông số con: khai báo trong khối "Cây thông số cha/con" (`_bind_param_children`, sau nút khôi phục Mục 3);
   cha tắt (bỏ tích hoặc = 0) thì con mờ và khóa. Cập nhật bảng cây bên dưới.
- Ô số: thêm luật kiểm tra vào `NUMERIC_RULES` + `PARAM_NAMES` (thông số con: cả `PARENT_OF`) trong `trading_modules/param_rules.py`
  (ô sai tô đỏ, cần lưu ý tô cam; nút Lưu và "Áp Dụng Vào Bot Live" bị chặn khi còn ô đỏ; chỉ giao diện, bot vẫn đọc ô như cũ).
- Thông số riêng từng máy (KHÔNG chép khi Xuất / Nhập file cấu hình, người dùng yêu cầu 19/11): thêm vào `MACHINE_LOCAL_KEYS`
  (hiện: Magic, đường dẫn MT5, số luồng AI, toàn bộ Mục 5 Telegram); trạng thái riêng máy ở `MACHINE_LOCAL_STATE_KEYS`.
  Xuất / Nhập cấu hình THEO TỪNG TAB (21/11): file `XAU_settings_*.json` / `BTC_settings_*.json` chỉ chứa tab đang mở
  (`{"profile", "profiles": {tab: ...}}`, vẫn dùng được cho `--config`); nhập file của tab khác báo "Sai cấu hình", không đổi gì;
  nhập chỉ đổi tab đang mở; `PROFILE_IO_EXCLUDED` (khóa riêng máy + hf_token/hf_space) không xuất và giữ của máy này.
- Ô nhập (`_add_labeled_entry`, `_entry` Mục 6/7) dùng `_bind_buffered_entry` (10/12/2026, người dùng yêu cầu): đang gõ chỉ đổi biến đệm, biến thật (bot đọc) chỉ đổi khi rời ô / Enter / bấm chuột ra ngoài (`_on_global_click_commit_entry`). Ô tự làm riêng phải gọi hàm này.
- ĐƠN VỊ PIP (11/12/2026, người dùng yêu cầu, đợt 1 = Mục 6/7/8 + Telegram `set be`): ô theo giá ở Mục 6/7/8 HIỆN và NHẬN số pip, biến thật / file lưu / bot vẫn là GIÁ (`_bind_buffered_entry(..., scale=)`, `_add_labeled_entry(..., pip_pk=, pip_label=)`, `_entry(..., pip_pk=)` Mục 6/7; chữ '=x giá' cạnh ô `_pip_hint`). Cỡ pip mỗi mã: ô `pip` trong `manual_mgr` (Vàng 0.1, BTC 1, Dầu 0.01), `_pip_size(pk)` (luồng nền đọc bản chụp `_pip_snap`), đổi ô -> `_pip_refresh_all`. Copy kèo dùng pip Vàng; Mục 8 dùng mã tab đang mở. `set be30` = 30 pip. Bảng Thông số Backtest và Mục 1-4 VẪN theo giá (đợt 2 chưa làm).
- Luật mới cần replay được: `tools/live_replay.py --set <khóa>=<giá trị>` (chạy chính code live, không cần sửa tool).

**Cây thông số hiện tại** (cha → con):
| Cha | Con |
|---|---|
| `auto_be` (Tự dời SL về Entry) | `be_trigger_r` |
| `auto_trail` (Trailing) | `trail_dist_r` |
| `auto_rev_close` (Bảo vệ đảo chiều) | `rev_consensus`, `rev_be_consensus`, `rev_min_move`, `rev_loss_mode` |
| `basket_tp_usd` (> 0) | `basket_cooldown_mins` |
| `max_hold_mins` (> 0) | `max_hold_action` |
| `max_consec_loss` (> 0) | `cooldown_mins` |
| `fast_sl_cooldown_candles` (> 0) | `fast_sl_same_dir` |
| `confirm_entry_pa` | `pa_min_confirmations`, `pa_fail_open` |
| `min_entry_spacing` (> 0) | `halve_spacing_with_sl` |
| `recovery_close` (Gỡ vốn) | `recovery_mode` |
| `ai_selfcheck_n` (> 0) | `ai_selfcheck_candles`, `ai_selfcheck_min_pct` |
| `ssb_trail_price` (> 0, Mục 8) | `ssb_trail_be_spread` (16/12, tắt: chỉ trượt SL khi SL mới >= Entry + spread tick) |
| `ssb_pend_step` (> 0, Mục 8) | `ssb_pend_candle` (16/12, tắt: kéo lệnh chờ khi nến M1 đóng, đỏ kéo BUY, xanh kéo SELL; nhớ nến ở `pr['cc_t']`) |
`be_plus_price` dùng chung cho BE, giữ lệnh, đảo chiều nên không là con của mục nào.

**Giao diện 01/12/2026 (v1.3.64)**: ô cài đặt Lệnh tay + Copy kèo nằm ở MENU TRÁI Mục 6 / Mục 7 (`_build_menu_manual_sigcopy`, đổi ô lưu ngay, không theo ổ khóa/Lưu/Xuất-Nhập); 2 tab dưới chỉ còn trạng thái + bảng. Biểu đồ KHÔNG vẽ dự báo AI (`show_ai_chart_overlay=False`, nút ẩn); vẽ thêm lệnh TAY (Magic 0) / SIGNAL (copy) đang mở, lệnh chờ, SL/TP/mức dời BE (gộp mức trùng); lệnh ĐÃ ĐÓNG KHÔNG vẽ (người dùng chỉ xem ở tab Lịch sử) (`_draw_chart_extra_orders`; chữ ký `_chart_extra_sig` vào `_last_drawn_pos_sig`). Tin Telegram gỡ bàn phím cũ ở /start bị xóa ngay (deleteMessage).
**HIỆN/ẨN KHUNG (06/12/2026, v1.3.88)**: ô tick đầu menu `show_panels_var` (mặc định tick = hiện; khóa riêng máy `show_panels` trong MACHINE_LOCAL_STATE_KEYS): bỏ tick thì ẩn khung tín hiệu `live_sig_box` + bảng dưới `bottom_notebook` cho chart rộng (`_apply_panels_visibility`; màn hình Backtest không đụng khung tín hiệu, rời Backtest chỉ hiện lại khung khi ô đang tick). Kiểu rê chuột tự ẩn của v1.3.86 đã bỏ theo người dùng.
**LỆNH CHỜ 2 ĐẦU (08/12/2026, không dùng AI)**: (08/12 tối, người dùng chọn: nút 'Đặt BUY STOP + SELL STOP ngay' / 'Hủy cặp chờ' + Telegram `ss` / `ss btc` / `ss huy [mã]` DỜI sang Mục 8, dùng thông số Mục 8 qua `_ss_now(pk, cancel)` = lệnh bot 2 đầu SS_MAGIC auto=True, đặt mới thì hủy cặp cũ chưa khớp; Mục 6 bỏ ô/nút; `ss dau` báo không có Mục 8; lưu thông số đặt lệnh Mục 8 hoặc bật/tắt Lệnh ảo -> `_ss_auto_step` so chữ ký `_ss_cfg_sig` và đặt lại cặp ngay. Phần mô tả cũ bên dưới về ô Mục 6 chỉ còn giá trị lịch sử) nút 'Đặt BUY STOP + SELL STOP' / 'Hủy cặp chờ' trong thẻ từng mã Mục 6, Telegram `ss` / `ss btc` / `ss dau` / `ss huy [mã]` (`_ss_place`, `_ss_cancel`, `_ss_command`, bản chụp `_ss_cfg_snap`). Ô `ss_mode` (`SS_MODES`: 'Giá hiện tại' mặc định, hoặc 'Nến M1..H4' = đỉnh/đáy nến VỪA ĐÓNG `copy_rates_from_pos(...,1,1)` + đệm ss_dist, giá đã vượt đỉnh/đáy thì không đặt) + `ss_dist` (khoảng cách, Vàng 1) + `ss_lot` (0.01) trong `manual_mgr`. Kiểu giá hiện tại: BUY STOP ask+dist, SELL STOP bid-dist, SL theo ô `sl_usd` (bắt buộc > 0, mã phải BẬT quản lý lệnh tay), không TP, Magic 0, comment `KR_SS`; đăng ký trước vào `_mm_managed_map` (SL bot đặt) để khi khớp bộ lệnh tay quản lý (dời BE, trượt, chốt lời) dù bật `own_only`; `_ss_wait_set` giữ bản ghi lệnh chờ chưa khớp. `_ss_tick` mỗi giây trong `_realtime_tick_loop`: 1 bên khớp (positions hoặc history_orders state FILLED) -> hủy bên kia; người dùng tự hủy 1 bên -> giữ bên kia. Không tự hết hạn (người dùng chọn). File `stop_pairs.json` chỉ app thật (`_ss_path`). Replay không có (không chạy `__init__`).
**CÁCH VÀO LỆNH (08/12/2026, Mục 1, khóa hồ sơ `trade_method`, `TRADE_METHODS`, mặc định 'Phân tích AI')**: 'Buy Sell 2 đầu' = bot AUTO không chạy AI (`enqueue_ai_scan` trả False khi `_ss_mode_on`); `_auto_loop_worker` gọi `_ss_auto_step` (nến khung ô `ss_mode` Mục 6 vừa đóng, 'Giá hiện tại' thì khung vào lệnh; đang có lệnh Magic `SS_MAGIC`=20261208 (ảo 920261208) -> chờ (B1); còn cặp auto chưa khớp -> hủy rồi đặt lại (A1); đặt bằng `_ss_place(..., magic=_ss_magic(pk), auto=True)`), đổi về AI hoặc tắt AUTO -> `_ss_auto_cleanup` hủy cặp auto chưa khớp. Thông số bot 2 đầu ở **Mục 8** (khóa hồ sơ `ssb_mode/ssb_dist/ssb_lot/ssb_sl_usd/ssb_tp_usd/ssb_be_price/ssb_be_plus/ssb_trail_usd`, `SETTINGS_SECTION_MAP[8]`, `_build_menu_ss_bot`, chỉ hiện khi trade_method = Buy Sell 2 đầu, đọc bằng `_ss_bot_cfg(pk)`; KHÔNG dùng ô Mục 6). Lệnh SS_MAGIC được `_manual_be_step(..., magics=_ss_magic_set(), st_key='<mã>|ss', kind='ss')` quản lý bằng thông số Mục 8 (gọi trong `_manual_mgr_tick`, BE 0 = tắt), Lịch sử/thống kê hồ sơ (PROFILE) gồm SS magic cùng loại thật/ảo (`_ss_magic_like`), biểu đồ vẽ như BOT. Cần `ssb_sl_usd` > 0. SIÊU SCALP NHANH (16/12/2026, người dùng duyệt): luồng nền `_ss_fast_loop` (`_ss_fast_pass`, nhịp `SS_FAST_SEC`=0.1s khi có lệnh hoặc cặp chờ (kéo lệnh chờ qua `_ss_tick_sync`, 1 luồng mỗi lúc), SL nhích theo từng điểm giá (`scalp_step_d` = point), chỉ app thật qua `_ss_path`) gọi `_ss_mgr_run` -> `_manual_be_step`; vòng giao diện dùng bảng `_ss_fast_rows` (< 2s) thay vì quản lý chồng; `_mbs_lock` (RLock) bọc mọi lần chạy `_manual_be_step` (giao diện chờ tối đa 0.3s); SL Siêu Scalp tính theo tick mới nhất (`px_now`: BUY Bid, SELL Ask) và gửi bằng `_modify_sltp_fast` (bị từ chối chỉ nghỉ 0.5s, lệnh khác vẫn 15s qua `fail_backoff`). Lệnh ẢO hỗ trợ lệnh CHỜ (PaperBroker: TRADE_ACTION_PENDING/REMOVE, `orders_get` gộp, `process()` khớp theo tick, ticket lệnh = ticket lệnh chờ). Replay/Backtest KHÔNG mô phỏng chế độ này (cần `_ss_cfg_snap` của app thật). ĐÁNH ĐẢO CHIỀU (16/12/2026, người dùng yêu cầu, ô `ssb_reverse` Mục 8, mặc định tắt = cách cũ): SELL LIMIT = Bid + khoảng cách (trên), BUY LIMIT = Ask - khoảng cách (dưới); `_ss_bot_cfg` đổi vai 2 ô: SL lệnh = ô `ssb_tp_price`, TP lệnh = ô `ssb_sl_price` (nhãn menu đổi theo `_ss_rev_relabel`, luật ô `param_rules` cũng đổi); cặp ghi `pr['rev']`, `_ss_trail_pending_pair` kéo LIMIT trên chỉ xuống / dưới chỉ lên (nến đỏ kéo lệnh trên, xanh kéo lệnh dưới), TP dời theo; TP <= spread thì chưa đặt cặp. EA `ea/KronosSieuScalp.mq5` v1.10 có `InpReverse` cùng luật (SL = InpTP, TP = InpSL). Màn hình chờ lúc mở app chỉ đóng khi AI phân tích xong lần đầu: chế độ này gọi `_finish_startup_loading` ở cổng `enqueue_ai_scan` (lỗi đứng 95% v1.3.93); thêm chốt tự đóng sau 3 phút (`_loading_t0`).
**LỆNH ẢO (01/12/2026)**: khóa `paper_trade` (tắt, Mục 1, riêng máy). `trading_modules/paper_broker.py` `PaperBroker` bọc MT5 thật, gắn thay biến `mt5` ở `_install_paper_broker` (chỉ app thật; replay không chạy `__init__`). Lệnh MỞ magic thuộc `paper_magics` hoặc lệnh có `position` = ticket ảo (>= 9e11) chạy ảo, còn lại chuyển thẳng MT5. positions/history = thật + ảo. Bật thì `_get_profile_magic_number` = magic ảo 900000000 + (magic % 1e8) -> thống kê/lịch sử tách riêng; `_get_bot_positions` nhận cả magic thật lẫn magic ảo. `_paper_tick` mỗi giây khớp SL/TP bằng `copy_ticks_from`. Lưu ở `paper_trades.json`. Telegram có tiền tố [LỆNH ẢO].
**Thông số mới gần đây** (mặc định, Mục): Tab **LỆNH TAY** (tab thứ 5, chỉ số 4 trong `bottom_notebook`; 29/11 người dùng yêu cầu bật/tắt riêng, thay ô `manual_be` ở Mục 3 của v1.3.53): KHÔNG thuộc hồ sơ XAUUSD/BTCUSD; bật/tắt RIÊNG từng mã Vàng/BTC (biến `manual_mgr_vars[pk]`), lưu khóa `manual_mgr` = {XAUUSD: {enabled, trigger_r=1.0, be_plus=0.2}, BTCUSD: {..., be_plus=5.0}} (+ sl_usd=0, tp_usd=0 mỗi mã; 30/11 thay auto_sl theo giá, khóa cũ không chuyển) trong user_settings.json (`_manual_mgr_settings_dict`/`_manual_mgr_apply_saved`, tự chuyển bộ phẳng v1.3.54 và ô cũ v1.3.53 sang Vàng), không xuất/nhập theo tab, không có trong Backtest. `_manual_mgr_tick` chạy mỗi giây trong `_realtime_tick_loop` kể cả khi bot dừng: lệnh Magic = 0 của mã tab XAUUSD / mã tab BTCUSD CÓ SL, lãi >= trigger_r x 1R (1R = Entry tới SL đầu tiên thấy; VÀNG từ 04/12, BTC + DẦU từ 06/12 (mặc định 3 / 100 / 0.1): lãi >= N GIÁ, lưu khóa `be_price`, ô vẫn là biến `trigger_r`, `_mm_trig_price`) -> dời SL về Entry + be_plus đúng 1 lần; Telegram (người điều khiển) `set sl10` / `set be3` / `set tp5` / `set on` / `set off` (gộp được, `set` = xem cả 3 mã) đổi ô Vàng; TRƯỢT SL theo lãi USD (06/12, ô `trail_usd` mỗi mã, 0 = tắt, `set tr2`): bậc 1 SL về Entry+BE+, bậc k khóa (k-1) x trail_usd USD, chỉ nhích lên, đổi USD ra giá theo lot, nhánh `tr_target` trong `_manual_be_step` (trước nhánh không-SL), chỉ ghi nhật ký không báo Telegram; (08/12) ô Chốt lời `tp_usd` > 0 và trượt bật: chạm Chốt lời KHÔNG đóng, trượt chỉ bắt đầu SAU mốc đó (lãi TP + k bậc -> SL khóa TP + (k-1) bậc), trượt tắt thì chốt ngay như cũ; GÁNH SL (06/12, ô `cover` mỗi mã, tắt, `set gop on/off`): mỗi chiều, lệnh tay lãi nhiều nhất kéo SL khóa = tổng USD lỗ-tại-SL của các lệnh tay khác cùng chiều (+BE+), lấy mức cao hơn với trượt SL (`cover_cand` trong `_manual_be_step`), lãi chưa đủ thì chờ; lệnh khác giữ SL riêng; CHỈ QUẢN LÝ LỆNH CHƯA CÓ SL/TP (06/12, ô `own_only` mỗi mã, mặc định BẬT theo người dùng, `set rieng on/off`): lần đầu thấy lệnh có SL hoặc TP -> `hands` (như lệnh GIỮ); lệnh bot quản lý (`_mm_managed_map`, file `manual_managed.json` chỉ app thật) mà SL/TP khác mức bot biết hoặc mức vừa gửi (`_mm_expect` trước mỗi lần bot sửa SL) -> người dùng tự kéo -> 11/12 (người dùng yêu cầu) bot VẪN quản lý, nhận mức mới vào bản ghi (trước đây thôi quản lý); muốn thôi thì /giu; Telegram `/quanly <ticket>` (11/12): bot nhận quản lý lệnh tay Magic 0 kể cả lệnh có SL/TP từ đầu (`_mm_adopt_command` -> set `_mm_adopt`, vòng `_manual_be_step` đưa vào `_mm_managed_map` với SL/TP hiện tại, bỏ khỏi `hands`; đang GIỮ thì bỏ giữ); MỨC BÁO TELEGRAM LỆNH TAY (06/12, ô `manual_notify_var` chung 3 mã, lưu khóa `manual_notify`, mặc định "Chỉ báo đóng lệnh", `set bao dong/het/tat`): `_cm_notify(..., event="close")` chỉ tin đóng lệnh qua khi mode close, tin đóng lệnh tay 1 dòng; luồng nền đọc `_mm_notify_mode`; CẢNH BÁO GIÁ (06/12) `cb xau 4000 [4050...] [ghi chú]` (08/12: chữ sau giá = ghi chú, báo kèm; lấy từ tin gốc giữ chữ hoa) / `cb xau off` / `cb off` / `cb` (mã xau/btc/usoil, `_pa_command`; `_pa_tick` mỗi giây trong `_realtime_tick_loop` so giá bid, chạm thì báo Telegram 1 lần rồi xóa; file `price_alerts.json` chỉ app thật; mã MT5 lấy bản chụp `_pa_sym_snap`); BTC / Dầu thêm chữ `btc` / `dau` (`set btc sl10`, `MM_SET_SYMBOLS`) (`_mm_set_command`, đọc bản chụp `_mm_cfg_snap`, ghi qua `_ui_after`); chưa có SL: ô sl_usd (USD, 0 = tắt) > 0 thì đặt SL sao cho chạm SL lỗ đúng sl_usd USD theo lot (tick_value/tick_size) 1 lần (người dùng bỏ thì không đặt lại; giá đã ngược quá mức thì chỉ báo), = 0 thì bỏ qua; ô tp_usd > 0: lệnh nào profit >= tp_usd thì đóng (`_close_single_pos` reason MTP, thử lại sau 10s); mã tắt thì chỉ hiện bảng. Replay không có lệnh tay nên không ảnh hưởng. (02/12) Mã thứ 3 **Dầu** `USOIL` (chỉ lệnh tay, KHÔNG có bot AI/tab hồ sơ): mã gõ ở ô `symbol` (mặc định USOILm, BE+ 0.02) trong `manual_mgr`, `_manual_mgr_symbol` luồng nền đọc bản chụp `_mm_sym_snap`; Báo cáo Telegram có mục LỆNH TAY DẦU; tab Lịch sử chọn Mã USOIL; dung sai riêng dầu trong `symbol_tolerances`. Tab **COPY KÈO** (tab thứ 6, chỉ số 5; người dùng yêu cầu 01/12): đọc tin bắn kèo (BUY/SELL + Entry + SL, TP tùy) của admin trong 1 nhóm Telegram người khác
(bot là thành viên, Privacy tắt ở BotFather) -> vào lệnh Vàng giá thị trường; parser thuần `trading_modules/signal_parser.py` (07/12: tin có cả chữ BUY và SELL -> chiều theo SL so với dòng Entry; tin có "lot 0.1"/"lot0.1"/"0.1 lot" -> mỗi lệnh đi lot đó, > `SIGCOPY_TIN_LOT_MAX`=1.0 thì bỏ, dùng ô lot); khóa `signal_copy` trong user_settings.json
(`SIGCOPY_DEFAULTS`, mặc định TẮT; số lệnh/kèo, lot, TP theo tin/TP1/không, lệch tối đa 2.0, dời SL về Entry khi chạm TP1/1R hoặc khi lãi đạt N giá `be_price`=5 (kiểu `price`, từng lệnh riêng, người dùng yêu cầu 01/12), BE+ 0.2; 09/12 ô `trail_price` (0 = tắt) trượt SL sau TP riêng từng lệnh: bật thì lệnh KHÔNG đặt TP trên sàn, mốc ghi comment `KRCP <TP1> <TP lệnh>`, đi quá mốc k bước -> SL khóa mốc + (k-1) bước, lệnh cũ có TP thì bot bỏ TP và nhớ mốc `_sigcopy_anchor`, trong `_sigcopy_be_step`; 11/12 ô `round_offset`=0.3 (người dùng chọn, 0 = tắt): CHỈ Entry 1 số chẵn dời ra số lẻ để khớp sớm hơn, khoảng dời ngẫu nhiên 0.111..ô, 3 chữ số lẻ không có số 0 (`odd_offset`, vd 3648.212), BUY +, SELL -, Entry sau theo bước giá, `shift_round_levels`; tin copy ghi 'Entry N #ticket' (`_sigcopy_tk`, map `_sigcopy_eno` chỉ trong bộ nhớ); tin lệnh chờ biến mất (hủy/khớp/không còn) gom 2 giây báo 1 tin, `_sigcopy_gone_flush`); Magic riêng `SIGCOPY_MAGIC`=20261201,
comment `KRCP <TP1>`. Cách vào mặc định "Từng mức Entry (lệnh chờ)" (`entry_levels`, ô `entry_step` 0 = theo Entry admin): mức đã chạm vào ngay, chưa tới đặt Limit (TRADE_ACTION_PENDING, thử RETURN/IOC/FOK); `_sigcopy_pending_step` tự hủy khi quá `pending_hours` (giờ server), giá vượt TP1 KHÔNG bỏ/hủy kèo (01/12), kèo trùng (cùng chiều+SL+TP1 còn lệnh, `_sigcopy_count_dup`) không vào thêm; ô `cancel_on_tp1` (tắt; 01/12): kèo (khóa `_sigcopy_key` = (BUY?, TP1)) đã có lệnh KHỚP mà giá chạm TP1 hoặc lệnh của kèo đã BE -> hủy lệnh chờ còn lại (`_sigcopy_kill_keys`); ô `follow_be_msg` (tắt): tin admin 'SL BE/dời SL về entry/BE/hòa vốn' (`is_be_message`) = nút Dời BE (`_sigcopy_be_command`: lệnh lãi đủ xa dời SL về Entry+BE+, lệnh lỗ dời TP về Entry+BE+, quá sát -> `_sigcopy_be_watch` thử lại mỗi giây); kèo gửi riêng cho bot (`_sigcopy_private`) và nút Telegram Dời BE/Chốt 50%/Đóng hết + hàng 2 Đóng/Hủy BUY, Đóng/Hủy SELL (13/12: CHỈ lệnh + lệnh chờ COPY KÈO đúng chiều, lệnh tay không đụng; tin kết quả ghi tên + vai trò người bấm) (`SIGCOPY_BUTTONS`; Đóng hết (13/12, người dùng chọn) = HỎI XÁC NHẬN (nút cp_close_ok/cp_close_no, hết hạn 60s) rồi hủy MỌI lệnh chờ + đóng MỌI lệnh mọi Magic của mã Vàng/BTC/Dầu (`_cp_close_everything`, `_cp_all_symbols`), chỉ chừa lệnh GIỮ; admin nhóm Telegram bấm được 3 nút khi bật ô `admin_buttons`; MỌI thành viên nhóm Mục 5 bấm được khi bật ô `all_buttons`; cả hai mặc định tắt); Telegram /copy_on /copy_off /copy /copy_cancel. (02/12) Lệnh copy + lệnh tay: báo Telegram khi dời BE / đặt SL / đóng lệnh (`_cm_track_closed` -> `_cm_notify_closed` tra deals, lệnh đóng bằng KR_CPALL không báo riêng; chỉ khi tính năng BẬT); lệnh GIỮ `/giu <ticket>` hoặc chỉ gửi số lệnh / #số / /số (người khác gõ số thì im lặng) `/bo_giu` (chỉ chủ bot, `_cm_protected`, file `protected_tickets.json` chỉ app thật): mọi nút/tự động copy+tay bỏ qua lệnh đó; Báo cáo có ID lệnh mở + lệnh chờ [bot/copy/tay/GIỮ] và thống kê ngày copy/tay (`_cm_today_stats`). Luồng nghe gọi `_sigcopy_route` trước lá chắn: tin nhóm bắn kèo KHÔNG BAO GIỜ được trả lời; chốt cứng trong `_telegram_api_call`/`_telegram_send_photo`
chặn mọi lệnh không phải get* tới nhóm đó. Luồng nền chỉ đọc `_sigcopy_snap` (cập nhật mỗi giây ở `_sigcopy_tick`). Ô 'ID nhóm chat' Mục 5 TRỐNG: người điều khiển gõ lệnh
trong nhóm bất kỳ vẫn được nhận, trả lời vào chat riêng (`_tg_sender_allowed`). Replay/Backtest không có Telegram nên không ảnh hưởng.
`sl_dir_pause_mins` (60, Mục 3; người dùng yêu cầu 10/12/2026, mặc định BẬT theo người dùng chọn: 2 lần liên tiếp lệnh bot cùng chiều chạm đúng SL (is_sl_loss + LOSS) -> nghỉ chiều đó N phút, chiều ngược vẫn vào; lệnh cùng chiều đóng trong 60s = 1 lần; lệnh đóng khác xen giữa cắt chuỗi; `_sl_dir_pause_step`, chặn qua `_is_cooldown_active(pk, action)`, trạng thái chỉ ở ctx), `ai_selfcheck_n` (0 = tắt, 3; người dùng duyệt 24/11: tự chấm AI, mỗi tín hiệu BUY/SELL chấm sau `ai_selfcheck_candles`=3 nến khung AI, N kết quả gần nhất (bỏ cũ > 3 giờ) đúng < `ai_selfcheck_min_pct`=50% -> chặn vào lệnh mới trong `_run_analysis_worker`; module thuần `trading_modules/ai_selfcheck.py`, điểm lưu `ai_selfcheck_state.json` chỉ khi app thật (`_ai_selfcheck_persist`). Đối chiếu lệnh thật máy 2 18-23/11: lệnh bị chặn KHÔNG xấu hơn lệnh được vào -> chưa khuyên bật), `ai_temperature` (0 = tự động, 4: > 0 thay T tự tính của Kronos qua `_apply_ai_temperature` ở live + Backtest cũ, Top-P vẫn tự động; người dùng yêu cầu 21/11), `halve_spacing_with_sl` (BẬT theo người dùng chọn 20/11, 2: lần phân tích bị siết 1/2 Max SL do RR < 2R
thì khoảng cách nhồi tối thiểu cũng /2; nơi gọi truyền `sl_halved` vào `execute_mt5_order`), `min_real_rr` (0 = tắt, 2: RR thật tối thiểu đo theo SL THẬT = SL AI + Giá an toàn, chặn trong `execute_mt5_order`; thêm 20/11 vì BTC Giá an toàn 150 + TP AI cho lệnh TP < SL), `debug_trace` (tắt, 4: ghi `logs/trace/trace_*.jsonl`), `recovery_close` (tắt, 3 nhóm giới hạn ngày: gỡ vốn; con `recovery_mode` mặc định "Dời SL khóa lãi rồi gồng tiếp" (23/11): dời SL khóa lỗ ròng ngày + đệm `be_plus_price` khi SL cách giá >= `min_stop_dist`, lệnh thành đã-BE; "Đóng lệnh ngay" = cách cũ),
`structure_direction` (tắt, 2: hướng theo đỉnh/đáy, replay kém, chưa khuyên bật), `fast_sl_same_dir` (tắt, 3: SL nhanh chỉ nghỉ chiều vừa thua), `allow_opposite_entry` (tắt, 2: vẫn vào lệnh ngược chiều khi lệnh cũ đang âm), `stack_half_be` (tắt, 3: n lệnh cùng chiều chưa BE tăng lên n>=2 -> n//2 lệnh giá xấu nhất vào `pending_be_exit_tickets` chờ Entry+BE+ thoát), `trend_filter` + `structure_conflict_mode` ĐÃ ẨN khỏi giao diện (18/11, người dùng không dùng): trend_filter mặc định tắt và bị đặt tắt mỗi lần nạp cấu hình; code lọc còn giữ, thử bằng `--set trend_filter=True`, `max_hold_mins` mặc định 15,
`max_hold_action` mặc định "Dời SL về BE+ (nếu lãi) & Dời TP về hòa (nếu lỗ)".
Mã lý do đóng lệnh ghi vào comment MT5 `KR_<mã>` (TIME, TIMEALL, BE, GOV, REV, REVCUT, BASKET, DAILY, MANUAL, ALL):
thêm nơi đóng lệnh mới thì truyền `reason` cho `_close_single_pos` và thêm nhãn vào `_kr_reasons`.

## Quy tắc an toàn (KHÔNG làm)
- KHÔNG `kill`/`taskkill` toàn bộ `python.exe` (có thể giết nhầm bot đang chạy). Dừng đúng tiến trình/tác vụ của mình.
- KHÔNG bấm huy hiệu cập nhật trong app: `kronos_updater.py` ghi đè file chính, không sao lưu (xem A29 trong AUDIT.md).
- KHÔNG đọc hay in token Telegram/Hugging Face, KHÔNG đọc `%APPDATA%\Kronos_MT5_Bot\user_settings.json` (chứa token). Log hoạt động có số tài khoản: không dán ra ngoài.
- KHÔNG sửa logic bản quyền: `kronos_license.py`, `kronos_updater.py` (chỉ báo cáo nếu thấy vấn đề).
- KHÔNG chạy bot thật, KHÔNG gọi MT5 thật trong lúc sửa code; kiểm thử bằng mock (`unittest.mock`). Agent -G chạy backtest chỉ ĐỌC dữ liệu.
- BTCUSD đang bị tắt tạm (người dùng quyết định); GIỮ nguyên code BTC. Việc tắt bằng `ENABLED_PROFILES` (P26-C) chưa làm, hiện chưa có trong code.
- KHÔNG commit `tools/scratch/`, `.gitattributes`, thư mục `model/weights/Kronos-*-Exness/`. Commit riêng cho từng mục; message ngắn, không dấu.
- Sau mỗi thay đổi: `python -m py_compile mt5_scalping_bot.py` rồi chạy toàn bộ test.

## Cách chạy
- Test: `python -m unittest discover -s tests` (hiện **838 test**, toàn bộ mock).
- Backtest (chỉ đọc dữ liệu MT5, mọi lệnh gửi bị chặn): `python tools/run_backtest.py --profile XAUUSD --symbol XAUUSDm --start 2026-11-03 --end 2026-11-07 --threads 6`
  (cờ: `--precision S1`, `--no-ai`, `--seed`, `--trend-filter on|off`, `--structure-conflict-mode neutral|analysis|scalp`; `--threads` tối đa = số lõi vật lý).
  Mặc định chế độ nến. Đừng tối ưu tham số theo số backtest.
- **Bộ phát lại live (CÔNG CỤ CHÍNH để đánh giá luật, từ 16/11/2026)**: `python -u tools/live_replay.py --profile BTCUSD --config "<file>" --start YYYY-MM-DD --end YYYY-MM-DD --threads 4`.
  Chạy CHÍNH code bot live (vòng tick + vòng nến + phân tích AI) trên tick quá khứ với sàn giả lập; mọi thông số cấu hình có hiệu lực.
  Đã đối chiếu 16/11: tín hiệu 18:45 và lệnh 19:00 khớp live (giá vào trùng 64387.48). Báo cáo phải nêu số "Lỗi ghi nhận trong code bot" (phải = 0).
  Khi sửa `_realtime_tick_loop`/`_auto_loop_worker` hoặc dùng hàm MT5 mới: cập nhật `tools/live_replay.py` (Replayer/FakeBroker) trong cùng việc.
  Giới hạn: lệnh khớp ở tick tại thời điểm quyết định (không có trễ mạng).
  AI KHÔNG ngẫu nhiên giữa các lần chạy: `kronos_engine` đặt hạt giống theo dữ liệu nến -> cùng nến cho cùng kết quả (19/11: 138/138 nến trùng hệt máy 2).
  `--ai-latency` mặc định 8.5s là thời gian AI của MÁY NÀY; máy 2 chỉ ~1.7s (phát hiện nến ~1.5s): so với máy 2 phải dùng `--ai-latency 1.7 --detect-delay 1.5`,
  nếu không lần kiểm tra Price Action/vùng canh lệch pha và lệnh vào khác. Đối chiếu live phải dùng ĐÚNG cấu hình theo từng giờ (log có dòng "Đã áp dụng ... Nút Lưu Cài Đặt")
  và bỏ các khoảng bot live không chạy. Chi tiết: `docs/SO_SANH_BACKTEST_LIVE_2026-11-19.md`.
  Rà 19/11: hết tạm nghỉ (chuỗi thua/SL nhanh/chốt chùm) live phân tích lại NGAY -> Replayer dừng đúng mốc đó (giữ pha giây vòng tick); nhảy nhàn rỗi tính mốc phát hiện nến CÒN PHÍA TRƯỚC (trước đây có thể bỏ sót 1 nến). Replayer chạy nhánh tab NGẦM: trạng thái chỉ ghi ctx mà tab đang mở bị `_sync_self_to_active_ctx` đè (vd basket_cooldown_until) thì backtest KHÁC live.
- **BACKTEST PHẢI GIỐNG BOT LIVE (bắt buộc, người dùng yêu cầu 18/11/2026):**
  1. Backtest/replay chạy theo file cấu hình y như bot live: MỌI khóa cấu hình có hiệu lực, không bỏ qua khóa nào.
     Dùng engine chạy CHÍNH code live (`tools/live_replay.py`), KHÔNG viết lại luật giao dịch trong engine riêng.
  2. Mỗi khi thêm/sửa luật live (vào/hủy/thoát lệnh, SL/TP, quản lý lệnh, tạm nghỉ...): kiểm tra backtest/replay áp dụng đúng y hệt
     trong CÙNG việc (thêm test hoặc chạy replay ngắn chứng minh); nếu replay dùng hàm MT5 mới thì cập nhật FakeBroker.
  3. Cấu hình backtest TÁCH khỏi cấu hình live: chỉnh thông số để test KHÔNG được làm đổi bot live.
     "Lấy từ Menu" = chép cấu hình live sang backtest; "Áp Dụng Vào Bot Live" = chép cấu hình backtest sang live (có xác nhận, liệt kê khóa thay đổi).
  4. Backtest trong app phải chạy ở tiến trình RIÊNG: `live_replay` thay mt5/time/datetime cấp module, chạy chung tiến trình sẽ phá bot live.
     Giới hạn luồng để không tranh CPU với bot live (Kernel-Power 41).
  5. Giao diện xem lại backtest: biểu đồ nến phát lại kiểu TradingView (tua 1x/2x/5x/10x..., tạm dừng, từng bước), thấy rõ điểm vào/SL/TP/thoát.
     Phải MƯỢT, không giật: tiến trình UI không chạy AI (tiến trình con tính), vẽ theo khung hình cố định, chỉ cập nhật phần thay đổi.
     (19/11, người dùng yêu cầu) Mở tab Backtest -> khung biểu đồ PHÍA TRÊN đổi sang màn hình Backtest riêng (giống tab Vàng/BTC);
     bấm chạy: nạp dữ liệu xong là biểu đồ CHẠY TRỰC TIẾP theo thời gian như thật (dòng tín hiệu AI, nến dự báo, vùng canh, lệnh, nhật ký),
     tua 1x..600x/"Tối đa", không vượt mốc đã tính (chờ AI như video đang tải).
  Trạng thái 19/11: ĐÃ LÀM cả 5 mục.
  - Mục 3: nút "⚙️ Thông số Backtest" = bảng riêng dựng từ `SETTINGS_SECTION_MAP` + `_param_meta` của menu (thông số mới thêm đúng 6 bước tự có),
    lưu `%APPDATA%/Kronos_MT5_Bot/backtest_settings.json` (không token), đọc bằng `_get_bt_cfg(pk)`.
  - Mục 1/4: tab Backtest mặc định engine "🧠 Code Live": `_start_live_engine_backtest` ghi job.json vào `backtest_runs/run_*`, chạy tiến trình con
    (mã nguồn: `python tools/live_replay.py --job`; bản .exe: chạy lại chính .exe với biến môi trường `KRONOS_REPLAY_JOB`,
    hook `_run_packed_replay_job_from_env` ở CUỐI mt5_scalping_bot.py nạp bt_ai_cache/run_backtest/live_replay từ core_engine.bin -> KHÔNG sửa launcher).
    Con: ưu tiên thấp, `_bt_child_threads()` luồng; tiến độ `progress.jsonl`, kết quả `result.json` + `player.npz` + `log.txt`; hủy = file `cancel`.
    `tools/binary_packer.py` phải gói 3 công cụ đó (đã thêm). Engine cũ vẫn chọn được ("⚡ Engine cũ", khác live).
  - Mục 5: `trading_modules/replay_player.py` (Tk Canvas, bộ hình nến dùng lại, ~60 khung/giây, đo ~5ms/khung). Nút "🎬 Xem phát lại", bấm đúp 1 lệnh.
    Xem trực tiếp: con ghi `player.npz` ngay sau khi nạp dữ liệu (sự kiện `data_ready`) + `events.jsonl` (`EventStream` trong live_replay:
    open/sltp/close/ai/zone/log/t; "ai" bắt từ lời gọi `_ui_after(0, _update_ui_results, ...)` của live). App: `chart_holder` chứa
    `live_chart_frame` hoặc `bt_ws_frame` (`_bt_set_workspace_visible`, gọi trong `_on_tab_changed`), trình phát nhúng `parent=bt_ws_body, live=True`;
    bảng lệnh chạy theo thời điểm đang phát khi còn đang tính (`_render_backtest_results(..., final=False)`), tính xong thì đủ lệnh.
    Đổi chữ ký `_update_ui_results` hoặc cách gọi nó ở live: sửa `simulate` (bắt sự kiện "ai") trong cùng việc.
    Tốc độ (19/11): backtest TẮT `debug_trace` (trace ghi nối 1 file/ngày dùng chung, file phình làm chậm 5 lần; muốn có: `--set debug_trace=True`), `install_fetch_memo` dùng lại bảng nến đã đóng (trả bản sao). KHÔNG bỏ qua giờ nghỉ phiên khi có lệnh mở (live thử sửa lệnh mỗi 15s, để lại trạng thái). Sàn giả từ chối mọi lệnh gửi khi không có tick > 60s (10018 Market closed) như MT5 thật.
  - Test có app thật + thanh Backtest phải patch `SETTINGS_DIR` sang thư mục tạm (không ghi APPDATA thật).
- **QUY TẮC ĐỘ TIN CẬY BACKTEST (bắt buộc, người dùng yêu cầu 16/11/2026):**
  1. Chạy `--precision S1` khi kết quả dùng để quyết định. Chế độ nến chỉ để kiểm tra nhanh, phải ghi rõ "chế độ nến, độ tin cậy thấp".
  2. Cấu hình backtest phải giống cấu hình live đang chạy. Khi người dùng đưa file cấu hình (xuất từ app, chép từ máy khác,
     ví dụ `Cấu Hình 1/1.json` = cấu hình TÀI KHOẢN THẬT) thì BẮT BUỘC chạy `--config "<file>"` (không ghi đè tay từng khóa);
     lot lấy theo file trừ khi truyền `--lot`. Báo cáo phải chép dòng "Thông số chính" in ra. Nêu rõ mọi tham số đã ghi đè bằng `--set`/cờ.
  3. Mỗi báo cáo backtest phải có mục **"Phần chưa giống live"**: liệt kê các khác biệt bên dưới có ảnh hưởng tới kết quả lần đó.
  4. Nếu luật đang thử nằm trong phần backtest CHƯA mô phỏng (ví dụ Price Action) thì KHÔNG kết luận từ backtest;
     nói thẳng điều đó và dùng log live / replay tick để đánh giá.
  5. Khi có log live cùng khoảng ngày: đối chiếu số lệnh, giờ vào, chiều lệnh giữa backtest và live, báo tỉ lệ khớp.
  6. Khi sửa luật vào/hủy/thoát lệnh ở live: sửa phần mô phỏng backtest tương ứng trong cùng việc; nếu chưa làm được thì thêm vào danh sách dưới.
- **Backtest còn KHÁC live (cập nhật mỗi khi thu hẹp được):** không có xác nhận Price Action; không xét lại cấu trúc lúc khớp lệnh canh vùng (v1.3.17);
  TP luôn = 2R (live dùng TP AI); không chia đôi SL tối đa; chỉ 1 lệnh mỗi lúc (không `max_pos`/nhồi lệnh); không cooldown, giới hạn lãi/lỗ ngày, khung giờ cấm,
  kiểm spread/`order_check`; hết giờ giữ lệnh đóng theo giá nến (live xử lý theo hành động cấu hình); không commission/slippage/swap;
  chế độ nến không thấy diễn biến trong nến (dùng S1); không có Cách vào lệnh 'Buy Sell 2 đầu'.
- Replay cổng canh vùng: `python tools/replay_gate.py [--poll-ms 100] [--grid]` phát lại tick CSV (`%APPDATA%\Kronos_MT5_Bot\replay_data`) vào
  `_check_pending_pullback_order`; chỉ đọc file, không MT5. Mẫu 1 đêm: không dùng để chọn luật.
- Kiểm tra demo thật: `python tools/demo_check.py` (MT5 thật, CHỈ tài khoản DEMO, có chốt an toàn); chỉ chạy khi người dùng yêu cầu rõ.

## Quy ước prompt
- Mã việc `P<số>-C` (giao Claude) / `P<số>-G` (giao Gemini); báo lại dạng `P<số>: <kết quả>` (ví dụ `P50-C: ...`).
- Mô hình/độ khó có thể ghi kèm (ví dụ "Sonnet 5.5 Medium", "Opus High"). Việc cần người dùng đồng ý trước khi sửa đánh dấu `[CẦN OK]`.
- Nếu để làm được việc phải sửa `mt5_scalping_bot.py` ngoài phạm vi được giao: DỪNG, báo cần sửa gì, chờ người dùng.
