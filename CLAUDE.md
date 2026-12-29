# Dự án: Kronos MT5 — Quản lý lệnh tay & Copy kèo Telegram

App quản lý lệnh tay + copy kèo Telegram cho **XAUUSDm** (Exness, hiện chạy tài khoản DEMO) trên MetaTrader5, giao diện Tkinter.
**18/12/2026 (người dùng yêu cầu): ĐÃ XÓA toàn bộ bot tự động** (bot AI Kronos Mục 1-4 cũ, Buy Sell 2 đầu / Siêu Scalp Mục 8 cũ,
Backtest + bộ phát lại, lệnh ảo, tự chấm AI). Còn lại (đánh số lại 18/12): Mục 1 cơ bản, Mục 2 Telegram, Mục 3 Lệnh tay, Mục 4 Copy kèo, biểu đồ,
Lịch sử + thống kê, Báo cáo + cảnh báo giá Telegram. Code cũ còn trong git (trước commit xóa trên nhánh `dev`).
File chính: `mt5_scalping_bot.py` (~11.000 dòng). Nhánh làm việc: `dev` (nhánh chính: `master`).
**GIAO DỊCH TIỀN THẬT: mọi thay đổi phải thận trọng.** Hai tab hồ sơ `XAUUSD` / `BTCUSD` (`pk`, `ctx = self.profile_ctx[pk]`) nay chỉ
giữ mã biểu đồ, khung, đường dẫn MT5, Telegram; chọn bằng nút Vàng / BTC trên thanh biểu đồ (`_switch_chart_symbol`).
Thư mục `model/` (mô hình Kronos) KHÔNG dùng nữa nhưng `tools/binary_packer.py` vẫn gói `model.*` vì `launcher.exe` đã cài trên
máy người dùng luôn nạp chúng trước bot (thiếu là không mở được app sau cập nhật). Bỏ hẳn chỉ khi phát hành bộ cài mới.
Đọc thêm: `HANDOFF.md`, `AUDIT.md` (phần lớn mục nói về bot AI cũ).


## Vai trò và cách làm việc
- **CLAUDE (-C)**: sửa code, chạy test mock. Được tự sửa code không đổi luật giao dịch (lỗi, log chẩn đoán, hiển thị UI, test, docs).
  Thay đổi ĐỔI LUẬT GIAO DỊCH (dời BE, SL/TP, trượt SL, chốt lời, copy kèo vào/hủy lệnh, mặc định cấu hình): chỉ ĐỀ XUẤT
  (bằng chứng, diff dự kiến, rủi ro, điều chưa chắc chắn), CHỜ người dùng xác nhận rồi mới sửa.
  VẪN CẦN hỏi: chạy app thật với MT5, chuyển sang tài khoản thật, tăng lot, đụng license/updater/token.
- **GEMINI (-G)**: chỉ chạy script/thống kê; CẤM sửa `.py`, không commit.
- Mỗi lúc chỉ MỘT agent được sửa file; mỗi lần giao MỘT việc. Người dùng nói tiếng Việt và muốn tiết kiệm token:
  trả lời ngắn, Grep rồi Read đúng đoạn, không đọc cả file.
- Khi báo cáo: nêu hàm đã sửa, git diff --stat, kết quả test, và NÊU RÕ điểm chưa chắc chắn (phần nào là suy luận, chưa kiểm chứng).
- Trả lời thắc mắc của người dùng (yêu cầu 20/11): câu đầu là kết luận, rồi giải thích bằng lời thường theo từng bước.
  KHÔNG liệt kê giá/công thức bắt người dùng đối chiếu biểu đồ; tối đa 1-2 con số nói bằng lời.

## Quy tắc code
- Sửa tối thiểu (minimal diff). Không refactor, đổi tên, định dạng lại code không liên quan.
- Giữ phong cách hiện có: comment và log tiếng Việt, log có emoji. `mt5_scalping_bot.py` dùng line ending CRLF: khi sửa bằng script phải giữ CRLF.
- Mọi lời gọi `mt5.*` nằm trong `with self._mt5_lock:` (RLock).
- Luồng nền KHÔNG gọi Tk trực tiếp (`root.after`, `*_var.get()`, `.config`, `winfo_*`): Tk bắt luồng nền chờ luồng giao diện, nếu đang giữ
  `_mt5_lock` thì treo app vĩnh viễn (24/11). Ô Telegram Mục 2 ở luồng nền: đọc qua `_tg_cfg` (bản chụp mỗi giây, 29/12). Dùng `self._ui_after` / `self.log` (luồng nền chỉ bỏ vào `_ui_call_queue`, `_ui_queue_pump` chạy).
  Treo >= 15 giây: `_ui_freeze_watchdog_loop` ghi ngăn xếp mọi luồng vào `app_error.log` (dòng `[UI_WATCHDOG]`).
- Không dùng `mt5.positions_get()` không có symbol; không lọc lệnh chỉ theo symbol. Dùng `_get_bot_positions` hoặc `_positions_get_checked`
  (kết quả None kèm `last_error()[0] == 1` nghĩa là danh sách rỗng, không phải lỗi; `_get_bot_positions` trả [] cả khi lỗi đọc).
- Luôn lọc theo Magic Number của profile; với deals tra magic của position gốc qua `_resolve_position_magic`. Không đụng lệnh tay (magic khác); ngoại lệ duy nhất: tab LỆNH TAY (bật thì chỉ dời SL lệnh Magic = 0 về BE+, `_manual_be_step`).
- Không retry lệnh MỞ MỚI khi gặp TIMEOUT/CONNECTION/None: kiểm tra lại positions để chống mở đúp lệnh.
- `d.time` / `pos.time` / `tick.time` của MT5 là giờ SERVER, không phải UTC; log bot ghi giờ VN (UTC+7). Cẩn thận khi so với `time.time()`.
- Thêm log chẩn đoán thì phải giới hạn tần suất và bọc `try/except`, không đổi điều kiện vào/hủy lệnh.
- Sửa file bằng script qua Bash heredoc: ký tự `\` có thể bị mất (`"\\n"` thành xuống dòng thật, `\t` thành tab).
  Tạo `\` bằng `bytes([92])`/`chr(92)` hoặc dùng `/`, rồi `py_compile` và kiểm tra nội dung chuỗi.


## Giao diện phải gọn gàng, dễ hiểu (bắt buộc, người dùng yêu cầu 17/12/2026)
- Mỗi khi thêm tính năng hoặc đổi giao diện: đặt ô vào ĐÚNG NHÓM theo ý nghĩa (không nối thêm xuống cuối Mục), sắp xếp lại cả Mục nếu thứ tự cũ không còn hợp lý.
- Mục dài chia nhóm có tiêu đề `─── TÊN NHÓM ───` (nhãn chữ vàng `GOLD_ACCENT`, cỡ 7 đậm); ô con thụt lề dưới ô cha; ô dùng chung cho nhiều chế độ không bị ẩn ở chế độ cần nó.
- Nhãn ngắn, rõ, cùng một kiểu viết trong Mục (đơn vị trong ngoặc, '0=Tắt' khi 0 là tắt); không dùng icon/emoji trên nút/nhãn mới.
- Chỉ đổi vị trí/cách trình bày thì giữ nguyên khóa cấu hình và luật; báo người dùng bố cục mới khi bàn giao.


## Thêm thông số cấu hình mới (bắt buộc đủ các bước)
1. Ô thuộc hồ sơ tab (Mục 1 / Mục 2): khóa mặc định trong `_base_profile_settings` (dùng cho CẢ `XAUUSD` và `BTCUSD`),
   thêm vào `_get_settings_vars_map`, `SETTINGS_SECTION_MAP` (nút "Khôi phục mặc định" Mục 1 / 5).
   Ô Lệnh tay (Mục 3): `MANUAL_MGR_DEFAULTS` + `manual_mgr_vars` + `_manual_mgr_settings_dict` / `_manual_mgr_apply_saved`.
   Ô Copy kèo (Mục 4): `SIGCOPY_DEFAULTS` + `_sigcopy_cfg` (tính năng mới đổi luật: mặc định TẮT).
2. Ô giao diện (`tk.BooleanVar` + `_add_checkbutton`, hoặc `_add_labeled_entry` / `_entry` Mục 3/4) trong đúng Mục, đúng nhóm.
3. Mục giải thích trong `PARAM_HELP_GUIDE` (`title`, `what_is_it`, `how_to_set`) và truyền `help_key=` để có nút (?).
4. Ô số thuộc hồ sơ tab: luật kiểm tra trong `NUMERIC_RULES` + `PARAM_NAMES` của `trading_modules/param_rules.py`
   (ô sai tô đỏ, cần lưu ý tô cam; nút Lưu bị chặn khi còn ô đỏ; chỉ giao diện).

  Xuất / Nhập cấu hình THEO TỪNG TAB (21/11): file `XAU_settings_*.json` / `BTC_settings_*.json` chỉ chứa tab đang mở
  (`{"profile", "profiles": {tab: ...}}`, nhập file của tab khác báo "Sai cấu hình", không đổi gì;
  nhập chỉ đổi tab đang mở; `PROFILE_IO_EXCLUDED` (khóa riêng máy) không xuất và giữ của máy này.
- Ô nhập (`_add_labeled_entry`, `_entry` Mục 3/4) dùng `_bind_buffered_entry` (10/12/2026, người dùng yêu cầu): đang gõ chỉ đổi biến đệm, biến thật (bot đọc) chỉ đổi khi rời ô / Enter / bấm chuột ra ngoài (`_on_global_click_commit_entry`). Ô tự làm riêng phải gọi hàm này.
- ĐƠN VỊ PIP (11/12/2026, người dùng yêu cầu, đợt 1 = Mục 3/4 + Telegram `set be`): ô theo giá ở Mục 3/4 HIỆN và NHẬN số pip, biến thật / file lưu / bot vẫn là GIÁ (`_bind_buffered_entry(..., scale=)`, `_add_labeled_entry(..., pip_pk=, pip_label=)`, `_entry(..., pip_pk=)` Mục 3/4; chữ '=x giá' cạnh ô `_pip_hint`). Cỡ pip mỗi mã: ô `pip` trong `manual_mgr` (Vàng 0.1, BTC 1, Dầu 0.01), `_pip_size(pk)` (luồng nền đọc bản chụp `_pip_snap`), đổi ô -> `_pip_refresh_all`. Copy kèo dùng pip Vàng; Mục 8 dùng mã tab đang mở. `set be30` = 30 pip. Bảng Thông số Backtest và Mục 1-4 VẪN theo giá (đợt 2 chưa làm).


**Giao diện 18/12/2026 (bỏ bot tự động)**: Menu trái Mục 1 (mã tab, đường dẫn MT5, số nến biểu đồ), Mục 2 Telegram, Mục 3 Lệnh tay,
Mục 4 Copy kèo. Dòng tiêu đề bên phải chỉ còn chữ (không còn tiến trình AI / công tắc AUTO). Tab dưới: LỆNH TAY | COPY KÈO |
LỊCH SỬ & XUẤT EXCEL | NHẬT KÝ (`_build_log_tab_ui`); số logic tab trong `_tab_logical_order`: 2 Lịch sử, 4 Lệnh tay, 5 Copy kèo, 6 Nhật ký.
Lịch sử luôn lấy MỌI lệnh của mã (tay + copy, không lọc Magic). Báo cáo Telegram chỉ còn tài khoản + thống kê lệnh copy/tay + lệnh mở/chờ;
nút Telegram chỉ còn "Báo cáo" (+ hàng nút copy kèo khi bật); nút bot cũ trên tin cũ chỉ trả lời "đã bỏ".
Lệnh Telegram còn: /menu, /stats, /copy_on, /copy_off, /copy, /copy_cancel, /giu, /bo_giu, /quanly, set ..., cb ..., <ID> chot 50 <giá>.

**Giao diện 01/12/2026 (v1.3.64), sửa 18/12**: ô cài đặt Lệnh tay + Copy kèo nằm ở MENU TRÁI Mục 3 / Mục 4 (`_build_menu_manual_sigcopy`, đổi ô lưu ngay, không theo ổ khóa/Lưu/Xuất-Nhập); 2 tab dưới chỉ còn trạng thái + bảng. Biểu đồ KHÔNG vẽ dự báo AI (`show_ai_chart_overlay=False`, nút ẩn); vẽ thêm lệnh TAY (Magic 0) / SIGNAL (copy) đang mở, lệnh chờ, SL/TP/mức dời BE (gộp mức trùng); lệnh ĐÃ ĐÓNG KHÔNG vẽ (người dùng chỉ xem ở tab Lịch sử) (`_draw_chart_extra_orders`; chữ ký `_chart_extra_sig` vào `_last_drawn_pos_sig`). Tin Telegram gỡ bàn phím cũ ở /start bị xóa ngay (deleteMessage).
**HIỆN/ẨN KHUNG (06/12/2026, v1.3.88)**: ô tick đầu menu `show_panels_var` (mặc định tick = hiện; khóa riêng máy `show_panels` trong MACHINE_LOCAL_STATE_KEYS): bỏ tick thì ẩn khung tín hiệu `live_sig_box` + bảng dưới `bottom_notebook` cho chart rộng (`_apply_panels_visibility`). Kiểu rê chuột tự ẩn của v1.3.86 đã bỏ theo người dùng.
**Thông số mới gần đây** (mặc định, Mục): Tab **LỆNH TAY** (tab thứ 5, chỉ số 4 trong `bottom_notebook`; 29/11 người dùng yêu cầu bật/tắt riêng, thay ô `manual_be` ở Mục 3 của v1.3.53): KHÔNG thuộc hồ sơ XAUUSD/BTCUSD; bật/tắt RIÊNG từng mã Vàng/BTC (biến `manual_mgr_vars[pk]`), lưu khóa `manual_mgr` = {XAUUSD: {enabled, trigger_r=1.0, be_plus=0.2}, BTCUSD: {..., be_plus=5.0}} (+ sl_usd=0, tp_usd=0 mỗi mã; 30/11 thay auto_sl theo giá, khóa cũ không chuyển) trong user_settings.json (`_manual_mgr_settings_dict`/`_manual_mgr_apply_saved`, tự chuyển bộ phẳng v1.3.54 và ô cũ v1.3.53 sang Vàng), không xuất/nhập theo tab, không có trong Backtest. `_manual_mgr_tick` chạy mỗi giây trong `_realtime_tick_loop` kể cả khi bot dừng: lệnh Magic = 0 của mã tab XAUUSD / mã tab BTCUSD CÓ SL, lãi >= trigger_r x 1R (1R = Entry tới SL đầu tiên thấy; VÀNG từ 04/12, BTC + DẦU từ 06/12 (mặc định 3 / 100 / 0.1): lãi >= N GIÁ, lưu khóa `be_price`, ô vẫn là biến `trigger_r`, `_mm_trig_price`) -> dời SL về Entry + be_plus đúng 1 lần; Telegram (người điều khiển) `set sl10` / `set be3` / `set tp5` / `set on` / `set off` (gộp được, `set` = xem cả 3 mã) đổi ô Vàng; TRƯỢT SL theo lãi USD (06/12, ô `trail_usd` mỗi mã, 0 = tắt, `set tr2`): bậc 1 SL về Entry+BE+, bậc k khóa (k-1) x trail_usd USD, chỉ nhích lên, đổi USD ra giá theo lot, nhánh `tr_target` trong `_manual_be_step` (trước nhánh không-SL), chỉ ghi nhật ký không báo Telegram; (08/12) ô Chốt lời `tp_usd` > 0 và trượt bật: chạm Chốt lời KHÔNG đóng, trượt chỉ bắt đầu SAU mốc đó (lãi TP + k bậc -> SL khóa TP + (k-1) bậc), trượt tắt thì chốt ngay như cũ; GÁNH SL (06/12, ô `cover` mỗi mã, tắt, `set gop on/off`): mỗi chiều, lệnh tay lãi nhiều nhất kéo SL khóa = tổng USD lỗ-tại-SL của các lệnh tay khác cùng chiều (+BE+), lấy mức cao hơn với trượt SL (`cover_cand` trong `_manual_be_step`), lãi chưa đủ thì chờ; lệnh khác giữ SL riêng; CHỈ QUẢN LÝ LỆNH CHƯA CÓ SL/TP (06/12, ô `own_only` mỗi mã, mặc định BẬT theo người dùng, `set rieng on/off`): lần đầu thấy lệnh có SL hoặc TP -> `hands` (như lệnh GIỮ); lệnh bot quản lý (`_mm_managed_map`, file `manual_managed.json` chỉ app thật) mà SL/TP khác mức bot biết hoặc mức vừa gửi (`_mm_expect` trước mỗi lần bot sửa SL) -> người dùng tự kéo -> 11/12 (người dùng yêu cầu) bot VẪN quản lý, nhận mức mới vào bản ghi (trước đây thôi quản lý); muốn thôi thì /giu; Telegram `/quanly <ticket>` (11/12): bot nhận quản lý lệnh tay Magic 0 kể cả lệnh có SL/TP từ đầu (`_mm_adopt_command` -> set `_mm_adopt`, vòng `_manual_be_step` đưa vào `_mm_managed_map` với SL/TP hiện tại, bỏ khỏi `hands`; đang GIỮ thì bỏ giữ); MỨC BÁO TELEGRAM LỆNH TAY (06/12, ô `manual_notify_var` chung 3 mã, lưu khóa `manual_notify`, mặc định "Chỉ báo đóng lệnh", `set bao dong/het/tat`): `_cm_notify(..., event="close")` chỉ tin đóng lệnh qua khi mode close, tin đóng lệnh tay 1 dòng; luồng nền đọc `_mm_notify_mode`; CẢNH BÁO GIÁ (06/12) `cb xau 4000 [4050...] [ghi chú]` (08/12: chữ sau giá = ghi chú, báo kèm; lấy từ tin gốc giữ chữ hoa) / `cb xau off` / `cb off` / `cb` (mã xau/btc/usoil, `_pa_command`; `_pa_tick` mỗi giây trong `_realtime_tick_loop` so giá bid, chạm thì báo Telegram 1 lần rồi xóa; file `price_alerts.json` chỉ app thật; mã MT5 lấy bản chụp `_pa_sym_snap`); BTC / Dầu thêm chữ `btc` / `dau` (`set btc sl10`, `MM_SET_SYMBOLS`) (`_mm_set_command`, đọc bản chụp `_mm_cfg_snap`, ghi qua `_ui_after`); chưa có SL: ô sl_usd (USD, 0 = tắt) > 0 thì đặt SL sao cho chạm SL lỗ đúng sl_usd USD theo lot (tick_value/tick_size) 1 lần (người dùng bỏ thì không đặt lại; giá đã ngược quá mức thì chỉ báo), = 0 thì bỏ qua; ô tp_usd > 0: lệnh nào profit >= tp_usd thì đóng (`_close_single_pos` reason MTP, thử lại sau 10s); mã tắt thì chỉ hiện bảng. Replay không có lệnh tay nên không ảnh hưởng. (02/12) Mã thứ 3 **Dầu** `USOIL` (chỉ lệnh tay, KHÔNG có bot AI/tab hồ sơ): mã gõ ở ô `symbol` (mặc định USOILm, BE+ 0.02) trong `manual_mgr`, `_manual_mgr_symbol` luồng nền đọc bản chụp `_mm_sym_snap`; Báo cáo Telegram có mục LỆNH TAY DẦU; tab Lịch sử chọn Mã USOIL; dung sai riêng dầu trong `symbol_tolerances`. Tab **COPY KÈO** (tab thứ 6, chỉ số 5; người dùng yêu cầu 01/12): đọc tin bắn kèo (BUY/SELL + Entry + SL, TP tùy) của admin trong 1 nhóm Telegram người khác
(bot là thành viên, Privacy tắt ở BotFather) -> vào lệnh Vàng giá thị trường; parser thuần `trading_modules/signal_parser.py` (07/12: tin có cả chữ BUY và SELL -> chiều theo SL so với dòng Entry; tin có "lot 0.1"/"lot0.1"/"0.1 lot" -> mỗi lệnh đi lot đó, > `SIGCOPY_TIN_LOT_MAX`=1.0 thì bỏ, dùng ô lot); khóa `signal_copy` trong user_settings.json
(`SIGCOPY_DEFAULTS`, mặc định TẮT; số lệnh/kèo, lot, TP theo tin/TP1/không, lệch tối đa 2.0, dời SL về Entry khi chạm TP1/1R hoặc khi lãi đạt N giá `be_price`=5 (kiểu `price`, từng lệnh riêng, người dùng yêu cầu 01/12), BE+ 0.2; 09/12 ô `trail_price` (0 = tắt) trượt SL sau TP riêng từng lệnh: bật thì lệnh KHÔNG đặt TP trên sàn, mốc ghi comment `KRCP <TP1> <TP lệnh>`, đi quá mốc k bước -> SL khóa mốc + (k-1) bước, lệnh cũ có TP thì bot bỏ TP và nhớ mốc `_sigcopy_anchor`, trong `_sigcopy_be_step`; 11/12 ô `round_offset`=0.3 (người dùng chọn, 0 = tắt): CHỈ Entry 1 số chẵn dời ra số lẻ để khớp sớm hơn, khoảng dời ngẫu nhiên 0.111..ô, 3 chữ số lẻ không có số 0 (`odd_offset`, vd 3648.212), BUY +, SELL -, Entry sau theo bước giá, `shift_round_levels`; tin copy ghi 'Entry N #ticket' (`_sigcopy_tk`, map `_sigcopy_eno` chỉ trong bộ nhớ); tin lệnh chờ biến mất (hủy/khớp/không còn) gom 2 giây báo 1 tin, `_sigcopy_gone_flush`); Magic riêng `SIGCOPY_MAGIC`=20261201,
comment `KRCP <TP1>`. Cách vào mặc định "Từng mức Entry (lệnh chờ)" (`entry_levels`, ô `entry_step` 0 = theo Entry admin): mức đã chạm vào ngay, chưa tới đặt Limit (TRADE_ACTION_PENDING, thử RETURN/IOC/FOK); `_sigcopy_pending_step` tự hủy khi quá `pending_hours` (giờ server), giá vượt TP1 KHÔNG bỏ/hủy kèo (01/12), kèo trùng (cùng chiều+SL+TP1 còn lệnh, `_sigcopy_count_dup`) không vào thêm; ô `cancel_on_tp1` (tắt; 01/12): kèo (khóa `_sigcopy_key` = (BUY?, TP1)) đã có lệnh KHỚP mà giá chạm TP1 hoặc lệnh của kèo đã BE -> hủy lệnh chờ còn lại (`_sigcopy_kill_keys`); ô `follow_be_msg` (tắt): tin admin 'SL BE/dời SL về entry/BE/hòa vốn' (`is_be_message`) = nút Dời BE (`_sigcopy_be_command`: lệnh lãi đủ xa dời SL về Entry+BE+, lệnh lỗ dời TP về Entry+BE+, quá sát -> `_sigcopy_be_watch` thử lại mỗi giây); kèo gửi riêng cho bot (`_sigcopy_private`) và nút Telegram Dời BE/Chốt 50%/Đóng hết + hàng 2 Đóng/Hủy BUY, Đóng/Hủy SELL (13/12: CHỈ lệnh + lệnh chờ COPY KÈO đúng chiều, lệnh tay không đụng; tin kết quả ghi tên + vai trò người bấm) (`SIGCOPY_BUTTONS`; Đóng hết (13/12, người dùng chọn) = HỎI XÁC NHẬN (nút cp_close_ok/cp_close_no, hết hạn 60s) rồi hủy MỌI lệnh chờ + đóng MỌI lệnh mọi Magic của mã Vàng/BTC/Dầu (`_cp_close_everything`, `_cp_all_symbols`), chỉ chừa lệnh GIỮ; admin nhóm Telegram bấm được 3 nút khi bật ô `admin_buttons`; MỌI thành viên nhóm Mục 2 bấm được khi bật ô `all_buttons`; cả hai mặc định tắt); Telegram /copy_on /copy_off /copy /copy_cancel. (02/12) Lệnh copy + lệnh tay: báo Telegram khi dời BE / đặt SL / đóng lệnh (`_cm_track_closed` -> `_cm_notify_closed` tra deals, lệnh đóng bằng KR_CPALL không báo riêng; chỉ khi tính năng BẬT); lệnh GIỮ `/giu <ticket>` hoặc chỉ gửi số lệnh / #số / /số (người khác gõ số thì im lặng) `/bo_giu` (chỉ chủ bot, `_cm_protected`, file `protected_tickets.json` chỉ app thật): mọi nút/tự động copy+tay bỏ qua lệnh đó; Báo cáo có ID lệnh mở + lệnh chờ [bot/copy/tay/GIỮ] và thống kê ngày copy/tay (`_cm_today_stats`). Luồng nghe gọi `_sigcopy_route` trước lá chắn: tin nhóm bắn kèo KHÔNG BAO GIỜ được trả lời; chốt cứng trong `_telegram_api_call`
chặn mọi lệnh không phải get* tới nhóm đó. Luồng nền chỉ đọc `_sigcopy_snap` (cập nhật mỗi giây ở `_sigcopy_tick`). Ô 'ID nhóm chat' Mục 2 TRỐNG: người điều khiển gõ lệnh
trong nhóm bất kỳ vẫn được nhận, trả lời vào chat riêng (`_tg_sender_allowed`). 
Mã lý do đóng lệnh ghi vào comment MT5 `KR_<mã>` (TIME, TIMEALL, BE, GOV, REV, REVCUT, BASKET, DAILY, MANUAL, ALL):
thêm nơi đóng lệnh mới thì truyền `reason` cho `_close_single_pos` và thêm nhãn vào `_kr_reasons`.

## Quy tắc an toàn (KHÔNG làm)
- KHÔNG `kill`/`taskkill` toàn bộ `python.exe` (có thể giết nhầm bot đang chạy). Dừng đúng tiến trình/tác vụ của mình.
- KHÔNG bấm huy hiệu cập nhật trong app: `kronos_updater.py` ghi đè file chính, không sao lưu (xem A29 trong AUDIT.md).
- KHÔNG đọc hay in token Telegram/Hugging Face, KHÔNG đọc `%APPDATA%\Kronos_MT5_Bot\user_settings.json` (chứa token). Log hoạt động có số tài khoản: không dán ra ngoài.
- KHÔNG sửa logic bản quyền: `kronos_license.py`, `kronos_updater.py` (chỉ báo cáo nếu thấy vấn đề).
- KHÔNG commit `tools/scratch/`, `.gitattributes`, thư mục `model/weights/Kronos-*-Exness/`. Commit riêng cho từng mục; message ngắn, không dấu.
- Sau mỗi thay đổi: `python -m py_compile mt5_scalping_bot.py` rồi chạy toàn bộ test.


## Cách chạy
- Test: `python -m unittest discover -s tests` (hiện **333 test**, toàn bộ mock).
- Đóng gói nhân bản cập nhật: `python tools/binary_packer.py <đường_dẫn_xuất>` (gói `model.*` + bot + `trading_modules/*`).


## Quy ước prompt
- Mã việc `P<số>-C` (giao Claude) / `P<số>-G` (giao Gemini); báo lại dạng `P<số>: <kết quả>` (ví dụ `P50-C: ...`).
- Mô hình/độ khó có thể ghi kèm (ví dụ "Sonnet 5.5 Medium", "Opus High"). Việc cần người dùng đồng ý trước khi sửa đánh dấu `[CẦN OK]`.
- Nếu để làm được việc phải sửa `mt5_scalping_bot.py` ngoài phạm vi được giao: DỪNG, báo cần sửa gì, chờ người dùng.
