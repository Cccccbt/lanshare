/*
 * 中英文切换。I18N.t('key', {变量}) 取文字；带 data-i18n / data-i18n-html / data-i18n-ph / data-i18n-title 的元素由 I18N.apply() 填充。
 * Language strings. Pick order: saved choice → ?lang= → browser language (zh* → 中文, otherwise English).
 */
(function (g) {
  'use strict';
  const DICT = {
    zh: {
      title: 'LanShare 互传', title_unread: '({n}) LanShare 互传', app_short: '互传',
      lang_btn: 'EN', lang_btn_title: 'Switch to English',
      sub: '手机 ⇄ 电脑', status_starting: '启动中…',
      ph_text: '粘贴链接或输入文字…',
      btn_file_desktop: '选文件', btn_file_mobile: '照片/文件',
      btn_send_clip: '发送剪贴板', btn_pull_clip: '取电脑剪贴板', btn_pull_clip_phone: '取对方剪贴板', btn_send: '发送',
      hint_composer: '回车发送，Shift+回车换行 · 文件可以直接拖进窗口 · Ctrl+V 可以粘贴截图或文件',
      hint_composer_mac: '回车发送，Shift+回车换行 · 文件可以直接拖进窗口 · ⌘V 可以粘贴截图或文件（截图到剪贴板：Control+Shift+⌘+4）',
      feed_title: '记录', feed_hint_guest: '图片可以长按保存', btn_clear: '清空',
      empty_host: '还没有记录。用手机扫码配对后就能互传了。', empty_guest: '还没有记录，发一条试试 👆',
      foot_p2p: '内容通过 WebRTC 在两台设备之间<b>点对点加密直传</b>，不会存到任何服务器。',
      foot_guest: '离开浏览器后连接会断开，回来会自动重连；断开期间发的内容会在连上后自动补发。',
      foot_host: '这个页面要一直开着（可以放在后台），手机才能连上。',
      foot_host_mobile: '这台手机要停在这个页面上（切到别的 App 或锁屏会断开，回来会自动重连）。',
      close: '关闭',
      repair_title: '这个配对链接之前已经解除过配对', repair_q: '要重新配对吗？',
      repair_yes: '重新配对', repair_no: '不用了',
      mobhost_title: '在手机上',
      mobhost_text: '<b>连电脑：</b>在电脑上打开这个网址，用这台手机扫电脑屏幕上的二维码。<br><b>连另一台手机：</b>让那台手机用相机扫下面的二维码。两台手机都要停在这个页面上。',
      qr_title: '用手机相机扫码配对', copy_link: '复制配对链接', share_link: '分享配对链接',
      copied_link: '已复制配对链接。把它发到另一台设备上打开，就能配对（和扫二维码一样）。',
      share_text: '打开这个链接，和我的设备配对互传：',
      own_link: '这是这台设备自己的配对链接，在这里打开没有作用。把它发到另一台设备上打开，才能配对。', new_qr: '换一个二维码',
      qr_hint: '扫一次就记住了。把网页添加到主屏幕，以后一点就连（iPhone：Safari「分享 → 添加到主屏幕」；Android：Chrome 菜单「添加到主屏幕」）。两台设备最好连同一个 Wi-Fi；学校、公司等公共网络通常不允许设备互连，可以让电脑连手机的个人热点。',
      paired_devices: '已配对的设备',
      remove_hint: '「移除」后对方会同步解除配对；对方不在线时，等它下次打开网页就会同步。',
      unpair: '解除配对', this_device: '这台设备叫', rename: '改名',
      relay_title: '中转服务器（可选）', relay_on_state: '已开启', relay_off_state: '未设置',
      relay_hint: '只有在学校、公司等网络上两台设备<b>连不通</b>时才需要。一般只在一台设备（电脑）上设置就够了，账号信息只保存在这台设备的浏览器里。<a href="https://github.com/Cccccbt/lanshare#中转服务器设置" target="_blank" rel="noopener">设置教程</a>',
      relay_server: '服务器', relay_user: '用户名', relay_pass: '密码', relay_save: '保存并测试', relay_clear: '清除',
      relay_need_server: '请先填写服务器地址', relay_testing: '正在测试中转服务器…（最多 10 秒）',
      relay_fail: '测试没通过：连不上这个中转服务器。请检查服务器地址、用户名和密码；都对的话，可能是当前网络挡住了它的端口。',
      relay_on: '中转服务器已开启。两台设备连不通时会自动走中转（内容仍然是加密的）。', relay_off: '已清除中转服务器设置。',
      rename_prompt: '给这台设备起个名字（对方会看到，比如“宿舍电脑”）：', renamed: '已改名为 {name}',
      guest_help: '一直连不上？在对方设备上打开这个网站并保持页面开着。如果对方换过二维码，请点「解除配对」后重新扫码。',
      settings_title: '收到内容时', opt_copy: '文字/链接自动复制到剪贴板',
      opt_download: '文件自动下载到「下载」文件夹', opt_notify: '弹出桌面通知',
      drop: '松开鼠标即可发送',

      dev_computer: '电脑', dev_phone: '手机', dev_device: '设备', dev_other: '对方',
      dev_windows: 'Windows 电脑', dev_android: 'Android 手机', dev_linux: 'Linux 电脑',
      dev_computer_s: '电脑', dev_phone_s: '手机', dev_device_s: '对方', dev_other_s: '对方',
      dev_windows_s: 'Windows 电脑', dev_android_s: 'Android 手机', dev_linux_s: 'Linux 电脑',
      list_sep: '、',
      err_generic: '出错了',
      st_receiving: '接收中 {p}', st_rx_failed: '接收中断了，请让对方重新发送',
      st_not_stored: '文件只在当时打开的页面里，刷新后已清除',
      st_waiting_host: '⏳ 等对方连上后自动发送', st_waiting_guest: '⏳ 等{name}连上后自动发送',
      st_sending: '发送中 {p}', st_sent: '已发出', st_delivered: '✓ 已送达',
      st_failed: '没发出去（页面刷新过），请重新发送',
      who_me: '↗ 我发出的',
      act_open: '打开', act_open_link: '打开链接', act_copy: '复制', act_more: '展开', act_less: '收起',
      act_download: '下载', act_save_photo: '存到相册 / 分享', act_share_file: '分享 / 存到文件',
      act_delete: '删除这条记录',
      copied: '已复制', copy_failed: '复制失败，请长按文字手动复制',
      fatal_lib: '连接组件没有加载出来，请检查网络后刷新页面',
      fatal_dup_tab: '这个网站好像已经在另一个标签页里打开了。请关掉多余的标签页后刷新。',
      fatal_browser: '这个浏览器不支持点对点连接，请换用 Safari / Chrome / Edge',
      toast_paired: '{name} 已配对', toast_unpaired: '{name} 已解除配对', toast_removed: '已移除 {name}',
      confirm_remove: '移除「{name}」？它需要重新扫码才能再连上。',
      confirm_unpair: '解除和{name}的配对？',
      confirm_clear: '清空这台设备上的所有记录？',
      confirm_new_qr: '换一个新的二维码？所有配对过的设备都会解除，需要重新扫码。',
      flash_unpaired_synced: '已解除配对，{name}那边也同步移除了。',
      flash_unpaired_pending: '已解除配对。{name}现在不在线，下次它在线时会自动同步。',
      flash_reset: '{name}换了新的二维码，已解除配对。需要重新扫码。',
      flash_removed: '{name}已经把这台设备移除了。要重新配对，再扫一次它的二维码。',
      flash_new_qr: '已换成新的二维码，之前配对的设备都已解除。',
      notif_from: '来自 {name}', copied_clip: '已复制到剪贴板', copied_received: '已把收到的文字复制到剪贴板',
      fn_text: '文字', fn_file: '文件', fn_shot: '截图',
      clip_unsupported: '浏览器不支持读取剪贴板', clip_empty: '剪贴板是空的',
      clip_read_failed: '读取剪贴板失败：请在浏览器提示时选“允许”',
      notice_clip_bg: '{name}上的 LanShare 页面不在最前面，读不到剪贴板。请在{name}上点一下这个页面再试，或在{name}上点「发送剪贴板」',
      notice_clip_empty: '{name}的剪贴板是空的',
      notice_clip_denied: '{name}的浏览器没有允许读取剪贴板，请在{name}上点「发送剪贴板」并允许',
      s_error: '出错了', s_connected: '已连接 {names}', s_server: '正在连接配对服务器…',
      s_wait_open: '等待手机打开网页', s_wait_scan: '等待手机扫码', s_no_direct: '连不通{name}',
      help_no_direct: '找到{name}了，但两台设备之间连不通。常见原因：学校、公司或公共 Wi-Fi 不允许设备互连，或者一边开着 VPN / 代理。可以试试：两边都连家里的 Wi-Fi，让电脑连这台手机的个人热点，或者设置一个「中转服务器」。',
      host_no_direct: '⚠️ {name}扫了码，但和这台设备之间连不通。学校、公司或公共 Wi-Fi 常会这样（或者一边开着 VPN / 代理）。可以试试：都连家里的 Wi-Fi，让电脑连手机的个人热点，或者在下面设置「中转服务器」。',
      ver_old: '旧版', ver_other_old: '{name}上的页面版本较旧{v}，刷新一下它就会更新到 {me}。', ver_self_old: '这个页面版本较旧（{me}），{name}已经是 {v}。刷新一下这个页面就能更新。',
      s_host_off: '{name}那边没打开', s_connecting: '正在连接{name}…',
      g_connected: '已连接 ✓', g_host_off: '{name}上的页面没打开', g_connecting: '连接中…',
      online: '在线', ago_offline: '离线', ago_now: '刚刚在线', ago_min: '{n} 分钟前在线',
      ago_hour: '{n} 小时前在线', ago_day: '{n} 天前在线',
      remove: '移除', no_devices: '还没有配对的设备',
      toast_not_connected_host: '对方还没连上，连上后会自动发送',
      toast_not_connected_guest: '{name}还没连上，连上后会自动发送',
      toast_no_pc: '还没连上{name}', toast_asking_clip: '正在向{name}要剪贴板…',
      notif_unsupported: '这个浏览器不支持通知', notif_denied: '浏览器没有允许通知',
    },
    en: {
      title: 'LanShare', title_unread: '({n}) LanShare', app_short: 'LanShare',
      lang_btn: '中文', lang_btn_title: '切换到中文',
      sub: 'Phone ⇄ Computer', status_starting: 'Starting…',
      ph_text: 'Paste a link or type something…',
      btn_file_desktop: 'Choose files', btn_file_mobile: 'Attach',
      btn_send_clip: 'Send clipboard', btn_pull_clip: 'PC clipboard', btn_pull_clip_phone: 'Their clipboard', btn_send: 'Send',
      hint_composer: 'Enter to send, Shift+Enter for a new line · Drag files into the window · Ctrl+V pastes screenshots or files',
      hint_composer_mac: 'Return to send, Shift+Return for a new line · Drag files into the window · ⌘V pastes screenshots or files (screenshot to clipboard: Control+Shift+⌘+4)',
      feed_title: 'History', feed_hint_guest: 'Long-press a photo to save it', btn_clear: 'Clear',
      empty_host: 'Nothing here yet. Scan the QR code with your phone to pair, then start sharing.',
      empty_guest: 'Nothing here yet — send something 👆',
      foot_p2p: 'Everything goes <b>directly between your two devices, encrypted</b> (WebRTC). Nothing is stored on any server.',
      foot_guest: 'Leaving the browser drops the connection. It reconnects when you come back, and anything sent in the meantime is delivered then.',
      foot_host: 'Keep this page open (a background tab is fine) so your phone can connect.',
      foot_host_mobile: 'Keep this page open on this phone. Switching apps or locking the screen disconnects; it reconnects when you come back.',
      close: 'Close',
      repair_title: 'This pairing link was unpaired earlier', repair_q: 'Pair again?',
      repair_yes: 'Pair again', repair_no: 'No thanks',
      mobhost_title: 'On a phone',
      mobhost_text: '<b>To connect a computer:</b> open this site on the computer and scan its QR code with this phone.<br><b>To connect another phone:</b> scan the QR code below with that phone’s camera. Keep this page open on both phones.',
      qr_title: 'Scan with your phone camera to pair', copy_link: 'Copy pairing link', share_link: 'Share pairing link',
      copied_link: 'Pairing link copied. Open it on another device to pair (same as scanning the QR code).',
      share_text: 'Open this link to pair with my device:',
      own_link: 'This is this device’s own pairing link, so opening it here does nothing. Open it on another device to pair.', new_qr: 'New QR code',
      qr_hint: 'You only need to scan once. Add the page to your home screen to reconnect with one tap (iPhone: Safari Share → Add to Home Screen; Android: Chrome menu → Add to Home screen). Both devices should be on the same Wi-Fi. School, office and other public networks usually block devices from reaching each other; connect the computer to your phone’s hotspot instead.',
      paired_devices: 'Paired devices',
      remove_hint: 'Removing a device unpairs it on that device too — right away if it’s online, otherwise the next time it opens this site.',
      unpair: 'Unpair', this_device: 'This device:', rename: 'Rename',
      relay_title: 'Relay server (optional)', relay_on_state: 'On', relay_off_state: 'Not set',
      relay_hint: 'Only needed when the two devices <b>can’t reach each other</b>, e.g. on school or office networks. Setting it on one device (usually the computer) is enough; the account details stay in this device’s browser. <a href="https://github.com/Cccccbt/lanshare/blob/main/README.en.md#relay-server-setup" target="_blank" rel="noopener">Setup guide</a>',
      relay_server: 'Server', relay_user: 'Username', relay_pass: 'Password', relay_save: 'Save and test', relay_clear: 'Clear',
      relay_need_server: 'Enter the server address first', relay_testing: 'Testing the relay server… (up to 10 s)',
      relay_fail: 'Test failed: couldn’t reach this relay server. Check the server address, username and password. If they’re right, this network may block its port.',
      relay_on: 'Relay server is on. When the devices can’t connect directly, traffic goes through the relay (still encrypted).', relay_off: 'Relay server settings cleared.',
      rename_prompt: 'Name this device (the other side will see it, e.g. “Dorm PC”):', renamed: 'Renamed to {name}',
      guest_help: 'Can’t connect? Open this site on the other device and keep the page open. If it made a new QR code, tap Unpair and scan again.',
      settings_title: 'When something arrives', opt_copy: 'Copy text and links to the clipboard',
      opt_download: 'Save files to the Downloads folder', opt_notify: 'Show desktop notifications',
      drop: 'Drop to send',

      dev_computer: 'Computer', dev_phone: 'Phone', dev_device: 'Device', dev_other: 'Other device',
      dev_windows: 'Windows PC', dev_android: 'Android phone', dev_linux: 'Linux PC',
      dev_computer_s: 'the computer', dev_phone_s: 'the phone', dev_device_s: 'the other device', dev_other_s: 'the other device',
      dev_windows_s: 'the Windows PC', dev_android_s: 'the Android phone', dev_linux_s: 'the Linux PC',
      list_sep: ', ',
      err_generic: 'Something went wrong',
      st_receiving: 'Receiving {p}', st_rx_failed: 'Transfer interrupted — ask the sender to send it again',
      st_not_stored: 'This file was only kept in that page session and is gone after reloading',
      st_waiting_host: '⏳ Will send when the other device connects', st_waiting_guest: '⏳ Will send when {name} connects',
      st_sending: 'Sending {p}', st_sent: 'Sent', st_delivered: '✓ Delivered',
      st_failed: 'Not sent (the page was reloaded) — please send it again',
      who_me: '↗ Sent by me',
      act_open: 'Open', act_open_link: 'Open link', act_copy: 'Copy', act_more: 'Show more', act_less: 'Show less',
      act_download: 'Download', act_save_photo: 'Save to Photos / Share', act_share_file: 'Share / Save to Files',
      act_delete: 'Delete this item',
      copied: 'Copied', copy_failed: 'Couldn’t copy — long-press the text to copy it',
      fatal_lib: 'The connection library didn’t load. Check your network and reload the page.',
      fatal_dup_tab: 'This site seems to be open in another tab. Close the extra tab and reload.',
      fatal_browser: 'This browser doesn’t support peer-to-peer connections. Please use Safari, Chrome or Edge.',
      toast_paired: '{name} paired', toast_unpaired: '{name} unpaired', toast_removed: 'Removed {name}',
      confirm_remove: 'Remove “{name}”? It will need to scan the QR code again to reconnect.',
      confirm_unpair: 'Unpair from {name}?',
      confirm_clear: 'Clear all history on this device?',
      confirm_new_qr: 'Create a new QR code? All paired devices will be unpaired and need to scan again.',
      flash_unpaired_synced: 'Unpaired. {name} has removed this device too.',
      flash_unpaired_pending: 'Unpaired. {name} is offline right now; it will be updated the next time it’s online.',
      flash_reset: '{name} made a new QR code, so this device was unpaired. Scan the new code to pair again.',
      flash_removed: '{name} removed this device. To pair again, scan its QR code.',
      flash_new_qr: 'New QR code created. All previously paired devices have been unpaired.',
      notif_from: 'From {name}', copied_clip: 'Copied to clipboard', copied_received: 'Copied the received text to the clipboard',
      fn_text: 'Text', fn_file: 'File', fn_shot: 'Screenshot',
      clip_unsupported: 'This browser can’t read the clipboard', clip_empty: 'The clipboard is empty',
      clip_read_failed: 'Couldn’t read the clipboard — choose Allow when the browser asks',
      notice_clip_bg: 'The LanShare page on {name} isn’t in front, so it can’t read the clipboard. Open the page on {name} and try again, or use Send clipboard there.',
      notice_clip_empty: 'The clipboard on {name} is empty',
      notice_clip_denied: 'The browser on {name} didn’t allow clipboard access. Use Send clipboard on {name} and choose Allow.',
      s_error: 'Error', s_connected: 'Connected: {names}', s_server: 'Connecting to pairing server…',
      s_wait_open: 'Waiting for your phone', s_wait_scan: 'Waiting for a scan', s_no_direct: 'Can’t reach {name}',
      help_no_direct: 'Found {name}, but the two devices can’t reach each other. Usually this is a school, office or public Wi-Fi that blocks devices from connecting, or a VPN / proxy on one side. Try putting both on your home Wi-Fi, connecting the computer to this phone’s hotspot, or setting up a relay server.',
      host_no_direct: '⚠️ {name} scanned the code but can’t reach this device. School, office and public Wi-Fi often do this (or a VPN / proxy on one side). Try your home Wi-Fi, connect the computer to the phone’s hotspot, or set up a relay server below.',
      ver_old: 'old', ver_other_old: '{name} is running an older page{v}. Reload it there to update to {me}.', ver_self_old: 'This page is out of date ({me}); {name} is on {v}. Reload this page to update.',
      s_host_off: '{name} is offline', s_connecting: 'Connecting to {name}…',
      g_connected: 'Connected ✓', g_host_off: 'The page isn’t open on {name}', g_connecting: 'Connecting…',
      online: 'Online', ago_offline: 'Offline', ago_now: 'Online just now', ago_min: 'Online {n} min ago',
      ago_hour: 'Online {n} h ago', ago_day: 'Online {n} d ago',
      remove: 'Remove', no_devices: 'No paired devices yet',
      toast_not_connected_host: 'The other device isn’t connected yet — it’ll be sent once it is',
      toast_not_connected_guest: '{name} isn’t connected yet — it’ll be sent once it is',
      toast_no_pc: 'Not connected to {name} yet', toast_asking_clip: 'Asking {name} for its clipboard…',
      notif_unsupported: 'This browser doesn’t support notifications', notif_denied: 'Notifications were not allowed',
    },
  };

  function pick() {
    const q = new URLSearchParams(location.search).get('lang');
    if (q === 'en' || q === 'zh') return q;
    try { const s = JSON.parse(localStorage.getItem('ls_lang') || 'null'); if (s === 'en' || s === 'zh') return s; } catch (e) {}
    const langs = (navigator.languages && navigator.languages.length) ? navigator.languages : [navigator.language || ''];
    for (const l of langs) {
      if (/^zh/i.test(l)) return 'zh';
      if (/^en/i.test(l)) return 'en';
    }
    return 'en';
  }
  let lang = pick();

  function t(key, vars) {
    let s = DICT[lang][key];
    if (s == null) s = DICT.zh[key];
    if (s == null) return key;   // 不是词条（比如旧版本存的整句提示），原样显示
    if (vars) {
      const cjk = c => /[\u3400-\u9fff]/.test(c || '');
      s = s.replace(/\{(\w+)\}/g, (m, k, off, all) => {
        if (vars[k] == null) return m;
        let v = String(vars[k]);
        if (cjk(all[off - 1]) && /^[A-Za-z0-9]/.test(v)) v = ' ' + v;
        if (cjk(all[off + m.length]) && /[A-Za-z0-9]$/.test(v)) v = v + ' ';
        return v;
      });
    }
    if (lang === 'en' && /^the /.test(s)) s = 'T' + s.slice(1);   // “the computer …” 放句首时大写；iPhone 这种不动
    return s;
  }

  function apply(root) {
    root = root || document;
    const html = document.documentElement;
    html.lang = lang === 'zh' ? 'zh-CN' : 'en';
    root.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
    root.querySelectorAll('[data-i18n-html]').forEach(el => { el.innerHTML = t(el.dataset.i18nHtml); });
    root.querySelectorAll('[data-i18n-ph]').forEach(el => { el.placeholder = t(el.dataset.i18nPh); });
    root.querySelectorAll('[data-i18n-title]').forEach(el => { el.title = t(el.dataset.i18nTitle); });
    const m = document.querySelector('meta[name="apple-mobile-web-app-title"]');
    if (m) m.content = t('app_short');
    html.classList.remove('lang-pending');
  }

  function set(l) {
    if (l !== 'zh' && l !== 'en') return;
    lang = l;
    try { localStorage.setItem('ls_lang', JSON.stringify(l)); } catch (e) {}
    apply();
  }

  g.I18N = { t, apply, set, get lang() { return lang; }, has: key => DICT.zh[key] != null };
})(window);
