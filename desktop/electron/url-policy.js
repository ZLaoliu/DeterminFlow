/**
 * url-policy.js - 外部链接白名单（纯函数，无 electron 依赖，便于测试）
 *
 * 对齐 Tauri 壳 is_allowed_external_url：
 * - https 一律放行
 * - http 仅放行 loopback（127.0.0.1 / localhost / ::1）
 * - 其余协议（file/javascript 等）拒绝
 */
"use strict";

function isAllowedExternalUrl(raw) {
  let url;
  try {
    url = new URL(raw);
  } catch {
    return false;
  }
  if (url.protocol === "https:") return true;
  if (
    url.protocol === "http:" &&
    /^(127\.0\.0\.1|localhost|\[::1\])$/.test(url.hostname)
  ) {
    return true;
  }
  return false;
}

module.exports = { isAllowedExternalUrl };
