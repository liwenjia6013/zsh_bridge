"""Web 控制台：HTTP 服务（端口默认 8080）——桥接状态总览 / 设备状态与控制 / 主题表 / 日志。"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import zlog
from .config_store import ConfigStore, ConfigStoreError
from .scanner import ScanManager

log = logging.getLogger("webui")

MAX_BODY = 512 * 1024

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>zsh-bridge 控制台</title>
<style>
:root{
  --c-bg:#0B1220; --c-surface:#111C2E; --c-surface-2:#17263B;
  --c-line:#25364B; --c-line-strong:#3A5168; --c-code:#08101D;
  --c-text:#E8EFF8; --c-text-muted:#93A4BA; --c-text-faint:#7C90A6; --c-disabled:#56687E;
  --c-accent:#38BDF8; --c-accent-weak:#0E2E41; --c-accent-ink:#05121D;
  --c-ok:#34D399; --c-ok-weak:#0D2B22;
  --c-warn:#FBBF24; --c-warn-weak:#33270A;
  --c-err:#F87171; --c-err-weak:#35181B;
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI",
               "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  --font-mono: ui-monospace, "SF Mono", "JetBrains Mono", Menlo, Consolas, monospace;
  --fs-11:11px; --fs-12:12px; --fs-13:13px; --fs-14:14px;
  --fs-16:16px; --fs-20:20px; --fs-22:22px; --fs-26:26px; --fs-28:28px;
  --sp-1:4px; --sp-2:8px; --sp-3:12px; --sp-4:16px;
  --sp-5:20px; --sp-6:24px; --sp-8:32px; --sp-10:40px;
  --r-sm:6px; --r-md:10px; --r-lg:14px; --r-full:999px;
  --sidebar-w:232px; --content-w:1144px; --page-pad:32px; --page-pad-sm:16px;
  --control-h:36px; --control-h-sm:30px; --touch-min:44px;
  --dur-fast:150ms; --dur-base:200ms;
  --ease-out:cubic-bezier(0.23,1,0.32,1);
  --bp-mobile:720px; --bp-compact:1024px; --tabbar-h:60px;
}
*{box-sizing:border-box}
html{background:var(--c-bg);color-scheme:dark}
body{margin:0;background:var(--c-bg);color:var(--c-text);font-family:var(--font-sans);font-size:var(--fs-14);line-height:22px}
button,input,select{font:inherit}
a{color:var(--c-accent);text-decoration:none}
code,.mono{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
[hidden]{display:none !important}
:focus-visible{outline:2px solid var(--c-accent);outline-offset:2px}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
.ic{display:inline-block;flex:none;vertical-align:middle}
.app{min-height:100vh}
.sidebar{position:fixed;inset:0 auto 0 0;width:var(--sidebar-w);background:var(--c-surface);border-right:1px solid var(--c-line);padding:16px 12px 14px;display:flex;flex-direction:column;gap:20px;z-index:20}
.brand{display:flex;align-items:center;gap:10px;padding:0 4px;color:var(--c-text)}
.brand-logo{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:8px;background:var(--c-accent);color:var(--c-accent-ink);flex:none}
.brand-text{display:flex;flex-direction:column;line-height:16px;min-width:0}
.brand-text b{font-size:var(--fs-14);font-weight:600;letter-spacing:.01em}
.brand-text small{font-size:10px;color:var(--c-text-faint);font-weight:400}
.nav-label{font-size:var(--fs-11);color:var(--c-text-faint);padding:0 8px;margin-bottom:6px}
.nav{display:flex;flex-direction:column;gap:4px}
.nav-item{display:flex;align-items:center;gap:10px;min-height:40px;padding:0 10px;border-radius:8px;color:var(--c-text-muted);font-size:var(--fs-13);font-weight:500;line-height:18px}
.nav-item .label{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nav-item.active{background:var(--c-accent-weak);color:var(--c-accent)}
.side-foot{margin-top:auto;background:var(--c-surface-2);border:1px solid var(--c-line);border-radius:var(--r-md);padding:10px 12px;font-size:var(--fs-11);color:var(--c-text-muted)}
.sf-line{display:flex;align-items:center;gap:6px;font-size:var(--fs-12);color:var(--c-text)}
.sf-uptime{font-size:var(--fs-12);color:var(--c-text-muted);margin:5px 0 4px;font-variant-numeric:tabular-nums}
.sf-note{color:var(--c-text-faint);line-height:16px}
.dot{display:inline-block;width:6px;height:6px;border-radius:50%;flex:none;background:var(--c-text-faint)}
.dot-ok{background:var(--c-ok)} .dot-err{background:var(--c-err)} .dot-warn{background:var(--c-warn)} .dot-muted{background:var(--c-text-faint)} .dot-accent{background:var(--c-accent)}
.main{margin-left:var(--sidebar-w);min-width:0}
#view{outline:none}
.page{max-width:1208px;margin:0 auto;padding:26px var(--page-pad) 64px;min-width:0;overflow-wrap:anywhere}
.page-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap}
.page-head h1{font-size:var(--fs-28);line-height:36px;font-weight:600;margin:0 0 4px}
.page-head .sub{font-size:var(--fs-13);line-height:20px;color:var(--c-text-muted);margin:0}
.page-head-right{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding-top:4px}
.pill{display:inline-flex;align-items:center;gap:6px;min-height:24px;border-radius:var(--r-full);padding:0 9px;font-size:var(--fs-11);line-height:16px;font-weight:500;background:var(--c-surface-2);color:var(--c-text-muted);border:1px solid transparent;white-space:nowrap}
.pill-ok{background:var(--c-ok-weak);color:var(--c-ok)} .pill-warn{background:var(--c-warn-weak);color:var(--c-warn)}
.pill-err{background:var(--c-err-weak);color:var(--c-err)} .pill-accent{background:var(--c-accent-weak);color:var(--c-accent)}
.pill-live{background:var(--c-surface-2);color:var(--c-text-muted);font-family:var(--font-mono)}
.block{margin-top:24px;min-width:0}
.block-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:10px}
.block-head h2,.section-h{font-size:var(--fs-16);line-height:24px;font-weight:600;margin:0}
.block-left{display:flex;align-items:center;gap:8px;min-width:0}
.caption{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint)}
.count-pill{display:inline-flex;align-items:center;border-radius:var(--r-full);background:var(--c-surface-2);padding:0 8px;min-height:22px;font-size:var(--fs-11);color:var(--c-text-muted)}
.footnote{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);margin:14px 0 0}
.loading-text{margin:10px 0 0}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:var(--control-h);padding:0 14px;border-radius:8px;border:1px solid transparent;font-size:var(--fs-13);line-height:18px;font-weight:600;cursor:pointer;white-space:nowrap;background:var(--c-accent);color:var(--c-accent-ink);transition:transform var(--dur-fast) var(--ease-out),background-color var(--dur-fast) var(--ease-out),border-color var(--dur-fast) var(--ease-out),color var(--dur-fast) var(--ease-out),opacity var(--dur-fast) var(--ease-out)}
.btn:active:not(:disabled){transform:scale(.97)}
.btn-primary{background:var(--c-accent);color:var(--c-accent-ink)}
.btn-secondary{background:var(--c-surface-2);border-color:var(--c-line);color:var(--c-text)}
.btn-weak{background:var(--c-accent-weak);color:var(--c-accent)}
.btn-danger{background:var(--c-err);color:var(--c-bg)}
.btn-text{background:transparent;border-color:transparent;color:var(--c-accent);padding:0 4px}
.btn-danger-text{background:transparent;border-color:transparent;color:var(--c-err);padding:0 4px}
.btn-sm{height:var(--control-h-sm);padding:0 10px;font-size:var(--fs-12)}
.btn:disabled{background:var(--c-surface-2);border-color:var(--c-line);color:var(--c-disabled);cursor:not-allowed;opacity:1}
.icon-btn{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;padding:0;border-radius:8px;border:1px solid var(--c-line);background:var(--c-surface-2);color:var(--c-text-muted);cursor:pointer}
.icon-btn:active:not(:disabled){transform:scale(.97)}
.chips{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}
.chip{display:inline-flex;align-items:center;justify-content:center;gap:5px;height:28px;padding:0 10px;border-radius:var(--r-full);border:1px solid transparent;background:transparent;color:var(--c-text-muted);font-size:var(--fs-12);cursor:pointer;white-space:nowrap}
.chip.active{background:var(--c-accent-weak);color:var(--c-accent)}
.chip:active{transform:scale(.97)}
.chip-static{display:inline-flex;align-items:center;height:22px;padding:0 7px;border-radius:var(--r-sm);background:var(--c-surface-2);color:var(--c-text-muted);font-size:var(--fs-11);white-space:nowrap}
.link-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}
.link-card{background:var(--c-surface);border:1px solid var(--c-line);border-radius:var(--r-md);padding:12px 14px;min-width:0}
.link-top{display:flex;align-items:center;gap:6px;color:var(--c-text-muted);font-size:var(--fs-12);min-width:0}
.link-top .name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
.link-value{font-size:var(--fs-16);line-height:22px;font-weight:600;margin-top:6px;display:flex;align-items:center;gap:6px}
.link-value.ok{color:var(--c-ok)} .link-value.err{color:var(--c-err)} .link-value.warn{color:var(--c-warn)} .link-value.muted{color:var(--c-text-muted)}
.link-desc{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);margin-top:2px;overflow-wrap:anywhere}
.dev-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.dev-card{background:var(--c-surface);border:1px solid var(--c-line);border-radius:12px;padding:16px;display:flex;flex-direction:column;gap:10px;min-width:0}
.dev-top{display:flex;align-items:flex-start;gap:10px;min-width:0}
.dev-ic{display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;border-radius:8px;background:var(--c-surface-2);color:var(--c-text-muted);flex:none}
.dev-title{min-width:0;flex:1}
.dev-name{font-size:var(--fs-16);line-height:22px;font-weight:600;overflow-wrap:anywhere}
.dev-sub{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);margin-top:2px;font-family:var(--font-mono)}
.status-pill{display:inline-flex;align-items:center;gap:5px;border-radius:var(--r-full);min-height:24px;padding:0 8px;font-size:var(--fs-11);line-height:16px;font-weight:500;white-space:nowrap;flex:none}
.status-pill.ok{background:var(--c-ok-weak);color:var(--c-ok)}
.status-pill.muted{background:var(--c-surface-2);color:var(--c-text-muted)}
.dev-read{min-width:0}
.read-label{font-size:var(--fs-11);line-height:16px;color:var(--c-text-muted)}
.read-line{display:flex;align-items:baseline;gap:5px;flex-wrap:wrap;margin-top:2px}
.read-value{font-size:var(--fs-26);line-height:30px;font-weight:600;font-variant-numeric:tabular-nums}
.read-unit{font-size:var(--fs-12);color:var(--c-text-muted);margin-left:2px}
.mode-chips{display:inline-flex;gap:5px;margin-left:8px;flex-wrap:wrap;vertical-align:middle}
.dev-ctl{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0}
.seg{display:inline-flex;background:var(--c-surface-2);border:1px solid var(--c-line);border-radius:8px;padding:2px;gap:2px;flex:none}
.seg-btn{min-width:40px;height:26px;padding:0 8px;border-radius:6px;border:0;background:transparent;color:var(--c-text-muted);font-size:var(--fs-12);cursor:pointer}
.seg-btn.is-active{background:var(--c-accent);color:var(--c-accent-ink);font-weight:600}
.seg-btn:disabled{color:var(--c-disabled);cursor:not-allowed}
.temp-ctl{display:flex;align-items:center;gap:4px;min-width:0}
.step-btn{width:28px;height:30px;padding:0;border-radius:6px;border:1px solid var(--c-line);background:var(--c-surface-2);color:var(--c-text);cursor:pointer;font-size:var(--fs-16);line-height:1}
.temp-input{width:52px;height:30px;border-radius:6px;border:1px solid var(--c-line);background:var(--c-surface-2);color:var(--c-text);text-align:center;padding:0 4px;font-variant-numeric:tabular-nums}
.temp-input::-webkit-inner-spin-button,.temp-input::-webkit-outer-spin-button{-webkit-appearance:none;margin:0}
.temp-input{-moz-appearance:textfield;appearance:textfield}
.btn-set{height:30px;padding:0 11px;font-size:var(--fs-12)}
.dev-error,.field-err{font-size:var(--fs-11);line-height:16px;color:var(--c-err);min-height:16px}
.dev-raw{font-family:var(--font-mono);font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);overflow-wrap:anywhere}
.empty-state{grid-column:1/-1;border:1px dashed var(--c-line);border-radius:12px;padding:28px 20px;text-align:center;background:var(--c-surface)}
.empty-state h3{font-size:var(--fs-16);margin:0 0 4px}
.empty-state p{font-size:var(--fs-13);color:var(--c-text-muted);margin:0 0 14px}
.empty-actions{display:flex;gap:8px;justify-content:center;flex-wrap:wrap}
.inline-empty{border:1px dashed var(--c-line);border-radius:10px;padding:18px;text-align:center;color:var(--c-text-muted);font-size:var(--fs-13);grid-column:1/-1}
.skel{background:var(--c-surface-2);border:1px solid var(--c-line);border-radius:12px}
.skel-card{min-height:170px}
.link-skel{min-height:96px;border-radius:var(--r-md)}
.banner{display:flex;align-items:flex-start;gap:8px;border-radius:var(--r-md);padding:10px 12px;font-size:var(--fs-12);line-height:18px;margin:12px 0;border:1px solid transparent}
.banner .banner-body{flex:1;min-width:0}
.banner strong{font-weight:600}
.banner-ok{background:var(--c-ok-weak);color:var(--c-ok)}
.banner-warn{background:var(--c-warn-weak);color:var(--c-warn)}
.banner-err{background:var(--c-err-weak);color:var(--c-err)}
.banner-info{background:var(--c-accent-weak);color:var(--c-accent)}
.banner-actions{display:flex;align-items:center;gap:6px;margin-left:8px;flex:none;flex-wrap:wrap}
.banner details{margin-top:6px;color:var(--c-text-muted)}
.banner ul{margin:4px 0 0;padding-left:18px}
.banner code{font-size:var(--fs-11)}
.log-tools{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.log-wrap{position:relative}
.log-scroll{background:var(--c-code);border:1px solid var(--c-line);border-radius:12px;padding:12px 16px;max-height:360px;overflow:auto;font-family:var(--font-mono);font-size:var(--fs-12);line-height:18px}
.log-line{display:flex;gap:8px;min-width:0;white-space:pre-wrap;overflow-wrap:anywhere}
.log-time{width:56px;flex:none;color:var(--c-text-faint)}
.log-level{width:38px;flex:none;font-weight:500}
.log-mod{width:62px;flex:none;color:var(--c-text-muted);overflow:hidden;text-overflow:ellipsis}
.log-msg{flex:1;min-width:0}
.lv-info{color:var(--c-accent)} .lv-warn{color:var(--c-warn)} .lv-err{color:var(--c-err)}
.log-empty{color:var(--c-text-faint)}
.log-latest{position:absolute;right:14px;bottom:14px;z-index:2}
.field{display:flex;flex-direction:column;gap:5px;min-width:0}
.field-top{display:flex;justify-content:space-between;align-items:baseline;gap:8px;min-width:0}
.field-label{font-size:var(--fs-12);line-height:18px;font-weight:500;color:var(--c-text-muted)}
.field-path{font-family:var(--font-mono);font-size:10px;line-height:14px;color:var(--c-text-faint);white-space:nowrap}
.field-hint{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);margin:0}
.field-hint.warn{color:var(--c-warn)}
.input{display:block;width:100%;height:var(--control-h);border-radius:8px;border:1px solid var(--c-line);background:var(--c-surface-2);color:var(--c-text);padding:0 10px;font-size:var(--fs-13);line-height:20px;min-width:0}
.input::placeholder{color:var(--c-text-faint);opacity:1}
.input:disabled{color:var(--c-disabled);cursor:not-allowed}
.input-wrap{position:relative;min-width:0}
.input-wrap .unit{position:absolute;right:10px;top:50%;transform:translateY(-50%);font-size:var(--fs-11);color:var(--c-text-faint);pointer-events:none}
.input-wrap .input.has-unit{padding-right:28px}
.field.has-error .input{border-color:var(--c-err);background:var(--c-err-weak)}
.field .field-err{display:none}
.field.has-error .field-err,.field-err.show{display:block}
select.input{appearance:auto}
select.input option{background:var(--c-surface);color:var(--c-text)}
.field-grid{display:grid;gap:12px 14px;min-width:0}
.grid-2{grid-template-columns:repeat(2,minmax(0,1fr))}
.grid-4{grid-template-columns:repeat(4,minmax(0,1fr))}
.grid-mqtt{grid-template-columns:minmax(150px,1fr) 92px 136px 186px}
.grow{flex:1;min-width:0}
.panel{background:var(--c-surface);border:1px solid var(--c-line);border-radius:var(--r-lg);padding:18px 20px;min-width:0}
.panel + .panel{margin-top:14px}
.panel h3{font-size:var(--fs-14);line-height:20px;margin:0 0 3px}
.panel .p-desc{font-size:var(--fs-12);line-height:18px;color:var(--c-text-muted);margin:0 0 12px}
.panel .p-desc:last-child{margin-bottom:0}
.cfg-layout{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:16px;align-items:start;margin-top:16px}
.side-panels .panel{padding:16px}
.cred-list{list-style:none;margin:8px 0 0;padding:0;font-family:var(--font-mono);font-size:var(--fs-11);line-height:22px;color:var(--c-text-muted)}
.cred-list li{display:flex;align-items:center;gap:6px}
.codeblock{background:var(--c-code);border:1px solid var(--c-line);border-radius:8px;padding:9px 10px;font-family:var(--font-mono);font-size:var(--fs-11);line-height:17px;white-space:pre-wrap;color:var(--c-text);margin:8px 0}
.savebar{display:flex;align-items:center;justify-content:space-between;gap:12px;background:var(--c-surface);border:1px solid var(--c-line);border-radius:var(--r-md);padding:10px 14px;margin-top:14px;position:sticky;bottom:12px;z-index:8}
.savebar .dirty{font-size:var(--fs-12);color:var(--c-warn)}
.savebar .dirty-off{font-size:var(--fs-12);color:var(--c-text-faint)}
.savebar-actions{display:flex;align-items:center;gap:6px;flex:none}
.br-layout{display:grid;grid-template-columns:300px minmax(0,1fr);gap:16px;margin-top:16px;align-items:start}
.br-aside{background:var(--c-surface);border:1px solid var(--c-line);border-radius:var(--r-lg);padding:14px;min-width:0}
.br-aside-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}
.br-aside-head h2{font-size:var(--fs-14);line-height:20px;margin:0}
.br-search{width:100%}
.dev-item{display:block;width:100%;text-align:left;border:1px solid transparent;background:transparent;border-radius:8px;padding:7px 8px;margin-top:4px;cursor:pointer;color:var(--c-text)}
.dev-item.active{background:var(--c-accent-weak);border-color:var(--c-line)}
.dev-item-name{font-size:var(--fs-13);line-height:18px;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dev-item-sub{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);font-family:var(--font-mono)}
.br-list-foot{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);margin-top:10px}
.br-empty-list{font-size:var(--fs-12);color:var(--c-text-muted);padding:12px 4px}
.br-editor{background:var(--c-surface);border:1px solid var(--c-line);border-radius:var(--r-lg);padding:20px;min-width:0}
.editor-top{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:14px}
.editor-title{font-size:var(--fs-20);line-height:26px;font-weight:600;margin:0}
.editor-sub{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);font-family:var(--font-mono);margin-top:2px}
.editor-section{border-top:1px solid var(--c-line);padding-top:14px;margin-top:14px}
.editor-section h3{font-size:var(--fs-13);line-height:20px;font-weight:600;margin:0 0 10px;color:var(--c-text-muted)}
.knx-table{display:flex;flex-direction:column;gap:6px}
.knx-head,.knx-row{display:grid;grid-template-columns:60px minmax(0,1fr) 140px 32px;gap:8px;align-items:center}
.knx-head{font-size:var(--fs-11);color:var(--c-text-faint)}
.knx-del{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border:0;background:transparent;color:var(--c-text-faint);cursor:pointer;border-radius:6px}
.add-map{background:transparent;border:0;color:var(--c-accent);padding:4px 0;cursor:pointer;font-size:var(--fs-12);display:inline-flex;align-items:center;gap:4px}
.icon-btn,.chip,.seg-btn,.step-btn,.knx-del{transition:transform var(--dur-fast) var(--ease-out),background-color var(--dur-fast) var(--ease-out),border-color var(--dur-fast) var(--ease-out),color var(--dur-fast) var(--ease-out),opacity var(--dur-fast) var(--ease-out)}
.seg-btn:active:not(:disabled),.step-btn:active:not(:disabled){transform:scale(.97)}
.br-footnote{border-top:1px solid var(--c-line);margin-top:16px;padding-top:12px}
.prefill-chips{display:flex;gap:5px;flex-wrap:wrap;margin-top:4px}
.br-footer{display:flex;justify-content:space-between;align-items:center;gap:10px;border-top:1px solid var(--c-line);margin-top:16px;padding-top:12px;flex-wrap:wrap}
.br-footer .dirty{font-size:var(--fs-12);color:var(--c-warn)}
.br-footer .dirty-off{font-size:var(--fs-12);color:var(--c-text-faint)}
.savebar button{min-height:34px}
.mobile-pick{display:none}
.bm-layout{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:16px;align-items:start;margin-top:16px}
.bm-table-wrap{background:var(--c-surface);border:1px solid var(--c-line);border-radius:var(--r-lg);padding:14px 16px;min-width:0}
.bm-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.bm-head h2{font-size:var(--fs-14);margin:0}
.bm-table{width:100%;border-collapse:collapse;table-layout:fixed}
.bm-table th{font-size:var(--fs-11);font-weight:400;color:var(--c-text-faint);text-align:left;padding:6px 4px;border-bottom:1px solid var(--c-line)}
.bm-table td{padding:10px 4px;border-bottom:1px solid var(--c-line);vertical-align:middle;font-size:var(--fs-12);min-width:0;overflow-wrap:anywhere}
.bm-table tr:last-child td{border-bottom:0}
.bm-topic{font-family:var(--font-mono);font-size:var(--fs-13);color:var(--c-text)}
.bm-devname{font-size:var(--fs-12);color:var(--c-text)}
.bm-devaid{font-family:var(--font-mono);font-size:var(--fs-11);color:var(--c-text-faint)}
.bm-actions{display:flex;gap:4px;align-items:center}
.bm-note{font-size:var(--fs-11);line-height:18px;color:var(--c-text-muted);margin-top:8px}
.bm-rules{display:flex;flex-wrap:wrap;gap:5px 10px;font-size:var(--fs-11);color:var(--c-text-muted)}
.bm-empty{padding:30px 10px;text-align:center;color:var(--c-text-muted);font-size:var(--fs-13)}
.bm-empty h3{font-size:var(--fs-16);margin:0 0 4px;color:var(--c-text)}
.bm-empty p{margin:0 0 12px}
.dialog{padding:0;border:1px solid var(--c-line);border-radius:var(--r-lg);background:var(--c-surface);color:var(--c-text);width:480px;max-width:calc(100vw - 32px);box-shadow:0 20px 60px rgba(0,0,0,.45)}
.dialog::backdrop{background:rgba(7,12,22,.64)}
.dialog-inner{padding:20px}
.dialog-title{font-size:var(--fs-16);line-height:24px;font-weight:600;margin:0 0 8px}
.dialog-body{font-size:var(--fs-13);line-height:20px;color:var(--c-text-muted)}
.dialog-actions{display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap;margin-top:18px}
.dialog-form{display:flex;flex-direction:column;gap:12px;margin-top:12px}
.toast-wrap{position:fixed;top:14px;right:16px;z-index:100;display:flex;flex-direction:column;gap:8px;align-items:flex-end;pointer-events:none}
.toast{display:flex;align-items:flex-start;gap:8px;max-width:min(360px,calc(100vw - 32px));background:var(--c-surface-2);border:1px solid var(--c-line);border-radius:var(--r-md);padding:10px 12px;font-size:var(--fs-13);line-height:18px;color:var(--c-text);box-shadow:0 8px 24px rgba(0,0,0,.32);animation:toast-in var(--dur-base) var(--ease-out)}
@keyframes toast-in{from{transform:translateY(8px);opacity:0}to{transform:none;opacity:1}}
.tabbar{display:none}
.nowrap{white-space:nowrap}
.tag-warn{color:var(--c-warn)}
.ptr{pointer-events:none}
@media (hover:hover) and (pointer:fine){
  .nav-item:hover{background:var(--c-surface-2);color:var(--c-text)}
  .nav-item.active:hover{background:var(--c-accent-weak);color:var(--c-accent)}
  .btn:hover:not(:disabled){filter:brightness(1.08)}
  .icon-btn:hover:not(:disabled){color:var(--c-text);border-color:var(--c-line-strong)}
  .chip:hover{background:var(--c-surface-2);color:var(--c-text)}
  .chip.active:hover{background:var(--c-accent-weak);color:var(--c-accent)}
  .seg-btn:hover:not(:disabled),.step-btn:hover:not(:disabled){border-color:var(--c-line-strong)}
  .dev-item:hover{background:var(--c-surface-2)}
  .dev-item.active:hover{background:var(--c-accent-weak)}
  .knx-del:hover{color:var(--c-err)}
  .btn-text:hover:not(:disabled),.add-map:hover{text-decoration:underline}
}

.loading-block{padding:28px 0;color:var(--c-text-muted);font-size:var(--fs-13)}
.scan-result-head{margin-top:14px;margin-bottom:10px;align-items:flex-end}
.scan-summary{display:grid;grid-template-columns:repeat(3,minmax(0,140px)) minmax(180px,1fr);gap:12px;align-items:center;background:var(--c-surface);border:1px solid var(--c-line);border-radius:var(--r-lg);padding:16px;margin-bottom:12px}
.cs-k{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint)}
.cs-v{font-size:var(--fs-28);line-height:34px;font-weight:600;font-variant-numeric:tabular-nums}
.cs-v.accent{color:var(--c-accent)}
.scan-source-lines{margin-left:auto;font-size:var(--fs-12);line-height:20px;color:var(--c-text-muted);display:flex;flex-direction:column;gap:4px;min-width:190px}
.scan-source{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.scan-filter-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:4px 0 8px}
.scan-search{width:260px;height:34px}
.scan-table-wrap{border:1px solid var(--c-line);border-radius:var(--r-lg);overflow:hidden;background:var(--c-surface)}
.scan-table{width:100%;border-collapse:collapse;table-layout:fixed}
.scan-table th{height:36px;padding:0 12px;text-align:left;font-size:var(--fs-11);font-weight:400;color:var(--c-text-faint);border-bottom:1px solid var(--c-line)}
.scan-table td{padding:8px 12px;border-bottom:1px solid var(--c-line);font-size:var(--fs-13);vertical-align:middle}
.scan-table tbody tr{height:56px}
.scan-table tbody tr:last-child td{border-bottom:0}
.scan-table th:nth-child(1),.scan-table td:nth-child(1){width:34%}
.scan-table th:nth-child(2),.scan-table td:nth-child(2){width:84px}
.scan-table th:nth-child(3),.scan-table td:nth-child(3){width:140px}
.scan-table th:nth-child(4),.scan-table td:nth-child(4){width:190px}
.scan-table th:nth-child(5),.scan-table td:nth-child(5){width:86px}
.scan-devname{font-size:var(--fs-14);line-height:20px;font-weight:500;overflow-wrap:anywhere}
.scan-sub{font-size:var(--fs-11);line-height:16px;color:var(--c-text-faint);font-family:var(--font-mono);overflow-wrap:anywhere}
.scan-online{display:inline-flex;align-items:center;gap:5px;font-size:var(--fs-12)}
.dps-err{color:var(--c-err);font-size:var(--fs-12)}
.dim{color:var(--c-text-faint)}
.scan-action{display:inline-flex;align-items:center;color:var(--c-accent);font-size:var(--fs-12);white-space:nowrap}
.scan-action.muted{color:var(--c-text-muted)}
.scan-running{padding:28px 24px;text-align:center}
.scan-running p{margin:8px auto 14px;max-width:520px}
.scan-timer{font-size:var(--fs-28);line-height:34px;font-weight:600;font-variant-numeric:tabular-nums;margin:8px 0 16px}
.scan-err-details{margin-top:8px;text-align:left;max-width:560px;margin-left:auto;margin-right:auto;color:var(--c-text-muted)}
.cfg-two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:14px}
.cfg-two .panel + .panel{margin-top:0}
.bm-conn-line{display:flex;align-items:center;gap:6px;font-size:var(--fs-13);margin-bottom:4px}
.bm-dp-default{font-size:10px;line-height:14px;color:var(--c-text-faint)}
.bm-table col.c-topic{width:110px}
.bm-table col.c-kind{width:100px}
.bm-table col.c-dp{width:64px}
.bm-table col.c-last{width:92px}
.bm-table col.c-actions{width:84px}

@media (max-width:1023px){
  .sidebar{width:72px;padding:16px 10px;align-items:center}
  .brand{padding:0}
  .brand-text,.nav-label,.nav-item .label,.sf-uptime,.sf-note,.sf-line .sf-label{display:none}
  .nav{width:100%;align-items:center}
  .nav-item{justify-content:center;padding:0;width:44px}
  .side-foot{width:44px;padding:10px;display:flex;justify-content:center}
  .main{margin-left:72px}
  .page{padding-left:24px;padding-right:24px}
  .cfg-layout,.bm-layout{grid-template-columns:minmax(0,1fr)}
  .side-panels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
  .side-panels .panel + .panel{margin-top:0}
  .br-layout{grid-template-columns:250px minmax(0,1fr)}
  .grid-mqtt{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media (max-width:719px){
  .sidebar{display:none}
  .main{margin-left:0}
  .page{padding:18px var(--page-pad-sm) calc(var(--tabbar-h) + 32px + env(safe-area-inset-bottom))}
  .page-head h1{font-size:var(--fs-22);line-height:28px}
  .tabbar{display:flex;position:fixed;left:0;right:0;bottom:0;height:calc(var(--tabbar-h) + env(safe-area-inset-bottom));padding-bottom:env(safe-area-inset-bottom);background:var(--c-surface);border-top:1px solid var(--c-line);z-index:30}
  .tab-item{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;color:var(--c-text-muted);font-size:var(--fs-11);line-height:14px;text-decoration:none;white-space:nowrap}
  .tab-item.active{color:var(--c-accent)}
  .tab-item .ic{width:18px;height:18px}
  .link-grid{grid-template-columns:1fr;gap:8px}
  .link-card{padding:10px 12px;display:grid;grid-template-columns:auto 1fr auto;column-gap:8px;align-items:center}
  .link-top{grid-column:1 / span 2;font-size:var(--fs-12)}
  .link-top .name{flex:0 0 auto}
  .link-value{grid-column:3;grid-row:1 / span 2;margin-top:0;font-size:var(--fs-14);justify-content:flex-end}
  .link-desc{grid-column:1 / span 3;margin-top:2px}
  .dev-grid{grid-template-columns:1fr;gap:10px}
  .dev-card{padding:14px}
  .dev-name{font-size:var(--fs-16)}
  .btn,.icon-btn,.seg-btn,.step-btn,.btn-set{min-height:var(--touch-min)}
  .icon-btn{width:var(--touch-min);height:var(--touch-min)}
  .chip{min-height:var(--touch-min);padding:0 14px}
  .seg-btn{min-width:44px;height:var(--touch-min)}
  .temp-input,.input,.step-btn{height:var(--touch-min);font-size:var(--fs-16)}
  .temp-input{width:58px}
  .btn-set{height:var(--touch-min);padding:0 14px}
  .step-btn{width:var(--touch-min)}
  .dev-ctl{gap:8px}
  .add-map{min-height:var(--touch-min);display:inline-flex;align-items:center}
  .icon-btn:disabled{color:var(--c-disabled);background:var(--c-surface-2);border-color:var(--c-line);cursor:not-allowed}
  .log-scroll{padding:10px 12px;font-size:var(--fs-11)}
  .log-time{width:50px}.log-level{width:34px}.log-mod{width:50px}
  .log-latest{min-height:var(--touch-min)}
  .field-grid,.grid-2,.grid-4,.grid-mqtt{grid-template-columns:1fr}
  .panel{padding:14px}
  .cfg-layout,.bm-layout{grid-template-columns:1fr}
  .side-panels{display:block}
  .side-panels .panel + .panel{margin-top:12px}
  .br-layout{display:block}
  .br-aside{display:none}
  .mobile-pick{display:block;margin-bottom:12px}
  .br-editor{padding:14px}
  .knx-head{display:none}
  .knx-row{grid-template-columns:56px minmax(0,1fr) 100px 44px;gap:6px}
  .knx-del{width:44px;height:44px}
  .savebar{position:sticky;bottom:calc(var(--tabbar-h) + env(safe-area-inset-bottom) + 8px);flex-wrap:wrap}
  .savebar .btn,.br-footer .btn{min-height:var(--touch-min)}
  .br-footer{position:sticky;bottom:calc(var(--tabbar-h) + env(safe-area-inset-bottom) + 8px);background:var(--c-surface);z-index:8}
  .dialog{width:100%;max-width:100%;margin:auto 0 0;border-radius:16px 16px 0 0;max-height:90vh;overflow:auto}
  .dialog-inner{padding:18px 16px}
  .toast-wrap{top:auto;bottom:calc(var(--tabbar-h) + env(safe-area-inset-bottom) + 10px);left:16px;right:16px;align-items:center}
  .toast{max-width:100%}
  .bm-table{display:block}
  .bm-table thead{display:none}
  .bm-table tbody{display:block}
  .bm-table tr{display:block;border:1px solid var(--c-line);border-radius:10px;padding:10px 12px;margin-bottom:8px}
  .bm-table td{display:block;border:0;padding:2px 0}
  .bm-actions{margin-top:8px}
  .bm-actions .btn-text{min-height:44px}
  .bm-table td[data-label]::before{content:attr(data-label);color:var(--c-text-faint);font-size:var(--fs-11);margin-right:6px}
  .scan-table-wrap{overflow:visible}
  .scan-table thead{display:none}
  .scan-table,.scan-table tbody,.scan-table tr,.scan-table td{display:block;width:100%}
  .scan-table tr{display:grid;grid-template-columns:minmax(0,1fr) auto;grid-template-areas:"dev bridge" "online dps" "action action";gap:6px 10px;border:1px solid var(--c-line);border-radius:12px;padding:12px;margin-bottom:10px;background:var(--c-surface)}
  .scan-table td{border:0;padding:0;min-width:0}
  .scan-table td:nth-child(1){grid-area:dev}
  .scan-table td:nth-child(2){grid-area:online}
  .scan-table td:nth-child(3){grid-area:bridge;justify-self:end;text-align:right}
  .scan-table td:nth-child(4){grid-area:dps;justify-self:end;text-align:right}
  .scan-table td:nth-child(5){grid-area:action}
  .scan-table td::before{content:none}
  .scan-action{display:flex;width:100%;min-height:var(--touch-min);align-items:center;justify-content:center;border:1px solid var(--c-line);border-radius:8px;background:var(--c-accent-weak);font-weight:600}
  .scan-action.muted{background:var(--c-surface-2);color:var(--c-text-muted)}
  .scan-search{width:100%!important}
  .scan-summary{grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
  .scan-filters{width:100%}
}

@media (max-width:719px){
  .scan-source-lines{grid-column:1 / -1;margin-left:0;min-width:0}
  .cfg-two{grid-template-columns:1fr}
  .bm-table colgroup{display:none}
  .scan-filter-row{flex-direction:column;align-items:stretch}
  .mobile-pick{display:flex !important;gap:8px;align-items:center}
  .mobile-pick .input{flex:1;min-width:0}
  .mobile-pick .btn{flex:none}
  .bm-layout > .side-panels .panel + .panel{margin-top:12px}
  .bm-table-wrap{padding:12px}
  .bm-actions .btn{min-height:var(--touch-min)}
  .scan-table tbody tr{height:auto}
  .scan-filters{flex-wrap:nowrap;overflow-x:auto;width:100%;padding-bottom:2px}
  .scan-filters .chip{flex:none}
  .scan-table td{width:auto !important}
  .scan-table td:nth-child(1){width:auto !important}
  .scan-table td:nth-child(2){width:auto !important}
  .scan-table td:nth-child(3){width:auto !important}
  .scan-table td:nth-child(4){width:auto !important}
  .scan-table td:nth-child(5){width:auto !important}
}

@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation:none !important;scroll-behavior:auto !important}
  .btn:active:not(:disabled),.icon-btn:active:not(:disabled),.chip:active,.seg-btn:active:not(:disabled),.step-btn:active:not(:disabled){transform:none !important}
}
</style>
</head>
<body>
<div class="app">
  <aside class="sidebar" aria-label="主导航">
    <a class="brand" href="#/overview" data-nav>
      <span class="brand-logo" id="brandLogo"></span>
      <span class="brand-text"><b>zsh-bridge</b><small>智好生活桥</small></span>
    </a>
    <div>
      <div class="nav-label">控制台</div>
      <nav class="nav" id="sideNav" aria-label="主导航"></nav>
    </div>
    <div class="side-foot">
      <div class="sf-line"><span class="dot dot-ok" id="sideDot"></span><span class="sf-label" id="sideLabel">运行中</span></div>
      <div class="sf-uptime" id="sideUptime">—</div>
      <div class="sf-note">仅内网使用 · 无登录鉴权</div>
    </div>
  </aside>
  <div class="main"><main id="view" tabindex="-1"></main></div>
  <nav class="tabbar" id="tabbar" aria-label="底部导航"></nav>
</div>
<dialog id="dlg" class="dialog" role="dialog" aria-modal="true"></dialog>
<div id="toasts" class="toast-wrap" aria-live="polite"></div>
<script>
'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

function esc(v) {
  return String(v === null || v === undefined ? '' : v).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
}
const pad2 = n => String(n).padStart(2, '0');
function hhmmss(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
}
function tsOfDate(ms) { return hhmmss(ms / 1000); }
function nowSS() { const d = new Date(); return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds()); }
function fmtDur(s) {
  s = Math.max(0, Math.floor(Number(s) || 0));
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d + ' 天 ' + pad2(h) + ':' + pad2(m);
}
function fmtElapsed(startedAt) {
  if (!startedAt) return '00:00';
  const s = Math.max(0, Math.floor(Date.now() / 1000 - Number(startedAt)));
  return pad2(Math.floor(s / 60)) + ':' + pad2(s % 60);
}
function hasVal(st, dp) {
  return !!st && Object.prototype.hasOwnProperty.call(st, dp) && st[dp] !== undefined && st[dp] !== null;
}
function truthyVal(v) {
  if (v === true || v === 1) return true;
  if (v === false || v === 0 || v === null || v === undefined) return false;
  const s = String(v).trim().toLowerCase();
  if (s === 'true' || s === 'on' || s === 'open' || s === '1') return true;
  if (s === 'false' || s === 'off' || s === 'close' || s === '0' || s === 'stop' || s === '') return false;
  const n = Number(s);
  return Number.isFinite(n) && n > 0;
}
function valText(v) {
  if (typeof v === 'string') return v;
  if (v === null || v === undefined) return '';
  if (typeof v === 'object') { try { return JSON.stringify(v); } catch (e) { return String(v); } }
  return String(v);
}
function sortedDps(st) {
  return Object.keys(st || {}).sort((a, b) => {
    const an = /^\d+$/.test(a), bn = /^\d+$/.test(b);
    if (an && bn) return Number(a) - Number(b);
    if (an !== bn) return an ? -1 : 1;
    return a.localeCompare(b);
  });
}
function dpsText(dps) {
  if (!dps || typeof dps !== 'object') return '';
  return sortedDps(dps).map(k => k + '=' + valText(dps[k])).join(' · ');
}
function rawStateText(st) {
  if (!st || !Object.keys(st).length) return '';
  return sortedDps(st).map(k => 'dp ' + k + '=' + valText(st[k])).join(' · ');
}
function deepCopy(o) { return JSON.parse(JSON.stringify(o)); }
function objEq(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

const ICON = {
  logo: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  overview: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  scan: '<circle cx="12" cy="12" r="2"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4"/><path d="M7.8 16.2a6 6 0 0 1 0-8.4"/><path d="M19.1 4.9a10 10 0 0 1 0 14.2"/><path d="M4.9 19.1a10 10 0 0 1 0-14.2"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.07 0l2-2a5 5 0 0 0-7.07-7.07l-1.5 1.5"/><path d="M14 11a5 5 0 0 0-7.07 0l-2 2a5 5 0 0 0 7.07 7.07l1.5-1.5"/>',
  cloud: '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>',
  sliders: '<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M1 14h6"/><path d="M9 8h6"/><path d="M17 16h6"/>',
  refresh: '<path d="M21 12a9 9 0 0 1-15.5 6.3L3 16"/><path d="M3 20v-4h4"/><path d="M3 12a9 9 0 0 1 15.5-6.3L21 8"/><path d="M21 4v4h-4"/>',
  plus: '<path d="M12 5v14"/><path d="M5 12h14"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  x: '<path d="M6 6l12 12"/><path d="M18 6L6 18"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5"/><path d="M14 11v5"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  server: '<rect x="2" y="3" width="20" height="7" rx="2"/><rect x="2" y="14" width="20" height="7" rx="2"/><path d="M6 6.5h.01"/><path d="M6 17.5h.01"/>',
  wifi: '<path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><path d="M12 20h.01"/>',
  zap: '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8Z"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  thermo: '<path d="M14 14.76V3.5a2 2 0 0 0-4 0v11.26a4.5 4.5 0 1 0 4 0Z"/>',
  wind: '<path d="M17.7 7.7a2.5 2.5 0 1 1 1.8 4.3H2"/><path d="M9.6 4.6A2 2 0 1 1 11 8H2"/><path d="M12.6 19.4A2 2 0 1 0 14 16H2"/>',
  bulb: '<path d="M9 18h6"/><path d="M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.3 1 2.3h6c0-1 .4-1.8 1-2.3A7 7 0 0 0 12 2Z"/>',
  blinds: '<path d="M3 4h18"/><path d="M4 4v16"/><path d="M20 4v16"/><path d="M8 8h8"/><path d="M8 12h8"/><path d="M8 16h8"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  arrow: '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
  minus: '<path d="M5 12h14"/>'
};
function icon(name, size = 18) {
  const inner = ICON[name] || '';
  return '<svg class="ic" width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + inner + '</svg>';
}

const NAV = [
  {id: 'overview', label: '现状', short: '现状', icon: 'overview'},
  {id: 'scan', label: '扫描设备', short: '扫描', icon: 'scan'},
  {id: 'bridges', label: '桥接设置', short: '桥接', icon: 'link'},
  {id: 'bemfa', label: '巴法云主题', short: '巴法云', icon: 'cloud'},
  {id: 'settings', label: '参数设置', short: '参数', icon: 'sliders'}
];
const ROUTE_IDS = NAV.map(n => n.id);
const TITLES = {overview: '现状', scan: '扫描设备', bridges: '桥接设置', bemfa: '巴法云主题', settings: '参数设置'};

function buildNav() {
  $('#brandLogo').innerHTML = icon('logo', 20);
  $('#sideNav').innerHTML = NAV.map(n =>
    '<a class="nav-item" href="#/' + n.id + '" data-nav data-route="' + n.id + '">' +
      icon(n.icon, 18) + '<span class="label">' + n.label + '</span></a>').join('');
  $('#tabbar').innerHTML = NAV.map(n =>
    '<a class="tab-item" href="#/' + n.id + '" data-nav data-route="' + n.id + '">' +
      icon(n.icon, 18) + '<span>' + n.short + '</span></a>').join('');
}
function updateNav(route) {
  $$('[data-route]').forEach(a => {
    const on = a.getAttribute('data-route') === route;
    a.classList.toggle('active', on);
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
}
function applySidebar(s) {
  if (!s) return;
  const uptime = $('#sideUptime'); if (uptime) uptime.textContent = fmtDur(s.uptime_s);
}

const state = {
  route: 'overview',
  query: new URLSearchParams(),
  status: null, statusAt: 0, statusErr: '',
  statusToken: 0, statusLoading: false,
  scan: null, scanErr: '',
  scanView: {filter: 'all', q: ''},
  ov: {filter: 'all', logFilter: 'all', tempEdits: {}, tempTouched: {}, tempErr: {}, busy: {}, devErr: {}, devSig: '', logStick: true, logSig: '', skeleton: true},
  br: {loading: false, error: '', writable: true, rev: '', devices: [], baseline: [], topics: [], sel: 0, search: '', prefill: null, dirty: false, saving: false, conflict: false, serverErrors: [], serverSummary: '', notice: null, success: null, warnings: [], touched: {}, showAll: false, loadToken: 0, initError: ''},
  bm: {loading: false, error: '', writable: true, rev: '', params: null, shadowed: {}, devices: [], topics: [], baseline: [], dirty: false, saving: false, conflict: false, serverErrors: [], serverSummary: '', notice: null, success: null, warnings: [], loadingToken: 0},
  st: {loading: false, error: '', writable: true, rev: '', params: null, baseline: null, shadowed: {}, dirty: false, saving: false, conflict: false, serverErrors: [], serverSummary: '', notice: null, success: null, warnings: [], loadingToken: 0, touched: {}},
  scanPoll: null, scanRetry: null, statusTimer: null, pageToken: 0
};
const firstSaveSeen = {devices: false, topics: false, params: false};
const READONLY_TEXT = 'config.yaml 当前不可写：请把 docker-compose.yml 的 ./config:/config:ro 改成 :rw 后重建容器。';
const SAVE_CONFIRM_BODY = 'YAML 注释与原有排版会丢失。旧文件会备份为 config.yaml.bak。保存后需重启容器生效。';

function bannerHTML(kind, body, actions) {
  const ico = kind === 'err' ? 'alert' : (kind === 'ok' ? 'check' : (kind === 'warn' ? 'alert' : 'info'));
  return '<div class="banner banner-' + kind + '"' + (kind === 'err' ? ' role="alert"' : '') + '>' +
    icon(ico, 16) + '<div class="banner-body">' + body + '</div>' +
    (actions ? '<div class="banner-actions">' + actions + '</div>' : '') + '</div>';
}

async function apiJson(url, opts = {}, timeoutMs = 10000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const headers = Object.assign({}, opts.headers || {});
    if (opts.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    const res = await fetch(url, Object.assign({}, opts, {headers, signal: ctrl.signal}));
    let data = null;
    try { data = await res.json(); } catch (e) { /* non-json */ }
    return {http: res.status, httpOk: res.ok, data: data || {}};
  } finally { clearTimeout(timer); }
}

function toast(msg, kind = 'ok') {
  const box = document.getElementById('toasts');
  if (!box) return;
  const t = document.createElement('div');
  t.className = 'toast';
  t.innerHTML = icon(kind === 'warn' ? 'alert' : (kind === 'err' ? 'alert' : 'check'), 16) + '<span></span>';
  t.querySelector('span').textContent = msg;
  box.appendChild(t);
  setTimeout(() => { if (t.parentNode) t.parentNode.removeChild(t); }, 3000);
}

function closeDialog() {
  const d = document.getElementById('dlg');
  if (d && d.open) d.close();
}

function confirmModal(opts) {
  return new Promise(resolve => {
    const d = document.getElementById('dlg');
    if (d.open) d.close();
    d.innerHTML = '<div class="dialog-inner">' +
      '<h3 class="dialog-title">' + esc(opts.title) + '</h3>' +
      '<div class="dialog-body">' + (opts.messageHtml || esc(opts.message || '')) + '</div>' +
      '<div class="dialog-actions">' + (opts.extraHtml || '') +
      '<button type="button" class="btn btn-secondary" data-choice="cancel">' + esc(opts.cancelText || '取消') + '</button>' +
      '<button type="button" class="btn ' + (opts.danger ? 'btn-danger' : 'btn-primary') + '" data-choice="confirm">' + esc(opts.confirmText || '确认') + '</button>' +
      '</div></div>';
    const prev = document.activeElement;
    let done = false;
    const finish = v => {
      if (done) return; done = true;
      d.removeEventListener('close', onClose);
      try { d.close(); } catch (e) {}
      resolve(v);
      if (prev && prev.isConnected) setTimeout(() => { try { prev.focus(); } catch (e) {} }, 0);
    };
    const onClose = () => {
      if (done) return; done = true; resolve(null);
      if (prev && prev.isConnected) setTimeout(() => { try { prev.focus(); } catch (e) {} }, 0);
    };
    d.addEventListener('close', onClose);
    d.querySelectorAll('[data-choice]').forEach(b => b.addEventListener('click', () => finish(b.getAttribute('data-choice'))));
    d.querySelectorAll('[data-dialog-extra]').forEach(b => b.addEventListener('click', () => finish(b.getAttribute('data-dialog-extra'))));
    d.onclick = e => { if (e.target === d) finish('cancel'); };
    d.showModal();
    const f = d.querySelector('[data-choice="cancel"]') || d.querySelector('button');
    if (f) try { f.focus(); } catch (e) {}
  });
}

async function tryNavigate(hash) {
  if (!hash) return;
  if (hash === (location.hash || '#/overview')) return;
  if (isDirty()) {
    const r = await confirmModal({title: '放弃未保存的更改？', message: '离开后，本页尚未保存的更改会丢失。', confirmText: '放弃', cancelText: '取消', danger: true});
    if (r !== 'confirm') return;
  }
  location.hash = hash;
}

function isDirty() {
  if (state.route === 'bridges') return !!state.br.dirty;
  if (state.route === 'bemfa') return !!state.bm.dirty;
  if (state.route === 'settings') return !!state.st.dirty;
  return false;
}

function parseHash() {
  const raw = (location.hash || '#/overview').replace(/^#/, '');
  const qi = raw.indexOf('?');
  const p = (qi < 0 ? raw : raw.slice(0, qi)).replace(/^\/+|\/+$/g, '') || 'overview';
  return {route: ROUTE_IDS.includes(p) ? p : 'overview', query: new URLSearchParams(qi < 0 ? '' : raw.slice(qi + 1))};
}

function clearPageTimers() {
  if (state.statusTimer) { clearInterval(state.statusTimer); state.statusTimer = null; }
  if (state.scanPoll) { clearInterval(state.scanPoll); state.scanPoll = null; }
  if (state.scanRetry) { clearTimeout(state.scanRetry); state.scanRetry = null; }
}

function onRoute() {
  const {route, query} = parseHash();
  if (!ROUTE_IDS.includes(((location.hash || '#/overview').replace(/^#\/?/, '').split('?')[0] || 'overview'))) {
    location.replace('#/overview');
    return;
  }
  clearPageTimers();
  state.pageToken++;
  state.route = route;
  state.query = query;
  updateNav(route);
  document.title = TITLES[route] + ' · zsh-bridge 控制台';
  closeDialog();
  if (route === 'overview') initOverview(state.pageToken);
  else if (route === 'scan') initScan(state.pageToken);
  else if (route === 'bridges') initBridges(state.pageToken);
  else if (route === 'bemfa') initBemfa(state.pageToken);
  else if (route === 'settings') initSettings(state.pageToken);
}

async function postConfig(section, rev, data) {
  if (!firstSaveSeen[section]) {
    const ok = await confirmModal({title: '保存并重写 config.yaml？', message: SAVE_CONFIRM_BODY, confirmText: '确认保存', cancelText: '取消'});
    if (ok !== 'confirm') return {kind: 'cancelled'};
    firstSaveSeen[section] = true;
  }
  try {
    const r = await apiJson('/api/config', {method: 'POST', body: JSON.stringify({section, rev, data})}, 15000);
    const j = r.data || {};
    if (r.httpOk && j.ok) return {kind: 'success', res: j};
    if (r.http === 409 || j.code === 'conflict') return {kind: 'conflict'};
    if (j.code === 'validation') return {kind: 'validation', errors: j.errors || [], msg: j.msg || ''};
    if (j.code === 'readonly') return {kind: 'readonly', msg: j.msg || READONLY_TEXT};
    return {kind: 'io', msg: j.msg || ''};
  } catch (e) {
    return {kind: 'io', msg: ''};
  }
}

function fieldErrorList(errors) {
  return (errors || []).map(e => '<li>' + esc(e.field || '') + '：' + esc(e.msg || '') + '</li>').join('');
}

function successBannerHTML(text, withDismiss) {
  return bannerHTML('ok', '<span>' + esc(text) + '</span>' +
    (withDismiss ? '<button type="button" class="btn btn-text" data-action="dismiss-success">知道了</button>' : ''));
}

/* ================= 现状查看 ================= */
function pageHead(title, subtitle, rightHtml) {
  return '<div class="page-head"><div><h1>' + esc(title) + '</h1><p class="sub">' + esc(subtitle) + '</p></div>' +
    '<div class="page-head-right">' + (rightHtml || '') + '</div></div>';
}

function overviewMarkup() {
  const linkSkel = '<div class="skel link-skel"></div>'.repeat(5);
  const devSkel = '<div class="skel skel-card"></div>'.repeat(3);
  return '<div class="page" id="page-overview">' +
    pageHead('现状', '网关、MQTT 与设备的运行状态，每 3 秒自动刷新。',
      '<span class="pill pill-live"><span class="dot dot-ok"></span>实时 · <span id="ovLiveTime">' + nowSS() + '</span></span>' +
      '<button type="button" class="icon-btn" id="ovRefresh" data-action="ov-refresh" aria-label="立即刷新">' + icon('refresh', 16) + '</button>') +
    '<div id="ovBanner" aria-live="polite"></div>' +
    '<section class="block">' +
      '<div class="block-head"><div class="block-left"><h2>链路状态</h2><span class="caption">5 条链路</span></div></div>' +
      '<div class="link-grid" id="linkGrid">' + linkSkel + '</div>' +
    '</section>' +
    '<section class="block">' +
      '<div class="block-head"><div class="block-left"><h2>设备与状态</h2><span class="count-pill" id="ovDevCount">…</span>' +
        '<span class="caption" id="ovLoading">加载中…</span></div>' +
        '<div class="chips" id="ovFilters"></div></div>' +
      '<div class="dev-grid" id="ovDevices" aria-busy="true">' + devSkel + '</div>' +
    '</section>' +
    '<section class="block">' +
      '<div class="block-head"><div class="block-left"><h2>运行日志</h2><span class="caption">最近 150 条 · 3 秒自动刷新</span></div>' +
        '<div class="log-tools"><div class="chips" id="logFilters"></div>' +
        '<button type="button" class="btn btn-secondary btn-sm" data-action="log-copy">' + icon('copy', 14) + '复制</button></div></div>' +
      '<div class="log-wrap"><div class="log-scroll" id="logScroll" tabindex="0" aria-label="运行日志"><div id="logLines"><div class="log-empty">加载中…</div></div></div>' +
        '<button type="button" class="btn btn-secondary btn-sm log-latest" id="logLatest" data-action="log-latest" hidden>回到最新</button></div>' +
      '<p class="footnote">自动滚动到最新；向上翻看时暂停滚动，并在右下角显示「回到最新」按钮。</p>' +
    '</section>' +
  '</div>';
}

function ovLinkCard(iconName, name, value, desc, cls) {
  return '<div class="link-card"><div class="link-top">' + icon(iconName, 16) +
    '<span class="name">' + esc(name) + '</span></div>' +
    '<div class="link-value ' + cls + '"><span class="dot ' + (cls === 'ok' ? 'dot-ok' : cls === 'err' ? 'dot-err' : cls === 'warn' ? 'dot-warn' : 'dot-muted') + '"></span>' + esc(value) + '</div>' +
    '<div class="link-desc">' + desc + '</div></div>';
}

function ovLinkCards(s) {
  const L = s.links || {};
  const g = L.gateway || {}, m = L.mqtt || {}, b = L.bemfa || {}, t = L.tuya || {}, k = L.knx_poll || {};
  const out = [];
  const gwCls = g.ok ? 'ok' : 'err';
  out.push(ovLinkCard('server', '中枢网关', g.ok ? '已登录' : '未连接',
    esc(g.host || '—') + (g.last_ok_ts ? ' · 最近 ' + hhmmss(g.last_ok_ts) : ' · 尚未登录成功'), gwCls));

  out.push(ovLinkCard('wifi', '本地 MQTT', m.ok ? '已连接' : '未连接',
    esc(m.host || '—') + ':' + esc(m.port || '—') + ' · 发现 ' + (m.discovery_count || 0) + ' 个实体', m.ok ? 'ok' : 'err'));

  let bVal, bCls, bDesc;
  if (!b.enabled) {
    bVal = '未启用'; bCls = 'muted';
    const noUid = !b.uid_mask || b.uid_mask === '—';
    bDesc = noUid ? 'BEMFA_UID 为空' : '无订阅主题';
  } else {
    bVal = b.ok ? '已连接' : '未连接'; bCls = b.ok ? 'ok' : 'err';
    bDesc = '订阅 ' + (b.topic_count || 0) + ' 个主题';
  }
  out.push(ovLinkCard('cloud', '巴法云', bVal, bDesc, bCls));

  const nt = t.devices || 0;
  let tVal, tCls;
  if (nt === 0) { tVal = '无设备'; tCls = 'muted'; }
  else if (t.ok) { tVal = '轮询正常'; tCls = 'ok'; }
  else if (!t.last_ts) { tVal = '等待轮询'; tCls = 'muted'; }
  else { tVal = '轮询失败'; tCls = 'err'; }
  out.push(ovLinkCard('zap', '涂鸦本地 Zigbee', tVal,
    nt + ' 台子设备' + (t.last_ts ? ' · 最近 ' + hhmmss(t.last_ts) : ' · 尚未轮询'), tCls));

  let kVal = '等待', kCls = 'muted';
  if (k.ok === true) { kVal = '正常'; kCls = 'ok'; }
  else if (k.ok === false) { kVal = '失败'; kCls = 'err'; }
  const kDesc = k.ts ? ('最近 ' + hhmmss(k.ts) + (k.module ? ' · 模块 ' + esc(k.module) : '')) : '尚未轮询';
  out.push(ovLinkCard('activity', 'KNX 轮询', kVal, kDesc, kCls));
  return out;
}

function ovFilterCounts(devs) {
  const c = {all: devs.length, ac: 0, hvac: 0, light: 0};
  devs.forEach(d => {
    if (d.type === 'ac') c.ac++;
    else if (d.type === 'thermostat' || d.type === 'freshair') c.hvac++;
    else if (d.type === 'light' || d.type === 'curtain') c.light++;
  });
  return c;
}
function ovFilterMatch(d, key) {
  if (key === 'all') return true;
  if (key === 'ac') return d.type === 'ac';
  if (key === 'hvac') return d.type === 'thermostat' || d.type === 'freshair';
  if (key === 'light') return d.type === 'light' || d.type === 'curtain';
  return true;
}
function ovFilteredDevices() {
  const devs = (state.status && state.status.devices) || [];
  return devs.filter(d => ovFilterMatch(d, state.ov.filter));
}
function ovFilterChipsHTML() {
  const devs = (state.status && state.status.devices) || [];
  const c = ovFilterCounts(devs);
  const defs = [['all', '全部'], ['ac', '空调'], ['hvac', '地暖 · 新风'], ['light', '灯 · 窗帘']];
  return defs.map(([k, label]) =>
    '<button type="button" class="chip' + (state.ov.filter === k ? ' active' : '') +
    '" data-ov-filter="' + k + '" aria-pressed="' + (state.ov.filter === k ? 'true' : 'false') + '">' +
    esc(label) + ' ' + c[k] + '</button>').join('');
}

function ovTypeIconName(t) {
  if (t === 'ac') return 'thermo';
  if (t === 'thermostat') return 'thermo';
  if (t === 'freshair') return 'wind';
  if (t === 'curtain') return 'blinds';
  return 'bulb';
}
const OV_MODE = {'0': '干燥', '1': '制热', '2': '自动', '3': '制冷', '9': '送风'};
const OV_FAN = {'1': '低风', '3': '中风', '5': '高风'};
function ovModeChipsHTML(st) {
  const out = [];
  if (hasVal(st, '4') && OV_MODE[String(st['4'])]) out.push(OV_MODE[String(st['4'])]);
  if (hasVal(st, '5') && OV_FAN[String(st['5'])]) out.push(OV_FAN[String(st['5'])]);
  return out.map(x => '<span class="chip-static">' + esc(x) + '</span>').join('');
}
function ovMainState(d) {
  const st = d.state || {};
  const has = hasVal(st, d.state_dp);
  return {has, on: has ? truthyVal(st[d.state_dp]) : false};
}
function ovStateActionVal(d) {
  const st = d.state || {};
  if (!hasVal(st, d.state_dp)) return null;
  if (d.type === 'curtain') {
    const s = String(st[d.state_dp]).toLowerCase();
    if (s === 'stop') return 'stop';
    return truthyVal(st[d.state_dp]) ? 'open' : 'close';
  }
  return truthyVal(st[d.state_dp]) ? 'true' : 'false';
}
function ovReadInfo(d) {
  const st = d.state || {};
  if (d.temp_dp) {
    const tv = hasVal(st, d.temp_dp) ? valText(st[d.temp_dp]) : null;
    return {label: '设定温度', value: tv === null ? '—' : tv + '°C'};
  }
  if (d.type === 'freshair' && hasVal(st, '102')) {
    return {label: '风挡', value: OV_FAN[String(st['102'])] || valText(st['102'])};
  }
  if (d.type === 'curtain') {
    const v = hasVal(st, d.state_dp) ? String(st[d.state_dp]).toLowerCase() : '';
    let vv = '—';
    if (v === 'stop') vv = '停';
    else if (hasVal(st, d.state_dp)) vv = truthyVal(st[d.state_dp]) ? '开' : '关';
    return {label: '窗帘状态', value: vv};
  }
  const ms = ovMainState(d);
  return {label: '开关状态', value: ms.has ? (ms.on ? '开' : '关') : '—'};
}
function ovTempValue(d) {
  if (Object.prototype.hasOwnProperty.call(state.ov.tempEdits, d.aid)) return state.ov.tempEdits[d.aid];
  const st = d.state || {};
  return hasVal(st, d.temp_dp) ? valText(st[d.temp_dp]) : '';
}
function ovTempNumbers(d) {
  const mn = Number(d.temp_min === undefined || d.temp_min === null ? 5 : d.temp_min);
  const mx = Number(d.temp_max === undefined || d.temp_max === null ? 35 : d.temp_max);
  return {min: Number.isFinite(mn) ? mn : 5, max: Number.isFinite(mx) ? mx : 35};
}
function ovTempMsg(d, rawVal) {
  const s = String(rawVal === null || rawVal === undefined ? '' : rawVal).trim();
  if (s === '') return '请输入温度';
  const n = Number(s);
  const {min, max} = ovTempNumbers(d);
  if (!Number.isFinite(n) || !Number.isInteger(n) || n < min || n > max) return '温度需在 ' + min + '–' + max + '°C 之间';
  return '';
}
function ovDevSub(d) {
  const trans = d.transport === 'knx' ? 'KNX' : 'Zigbee';
  if (d.transport === 'knx') return 'aid ' + d.aid + ' · KNX · 模块 ' + (d.module || '—');
  return 'aid ' + d.aid + ' · Zigbee · ' + (d.cid || '—');
}
function ovSegBtns(d) {
  const active = ovStateActionVal(d);
  const defs = d.type === 'curtain' ? [['open', '开'], ['stop', '停'], ['close', '关']] : [['true', '开'], ['false', '关']];
  return defs.map(([v, lab]) => '<button type="button" class="seg-btn' + (active === v ? ' is-active' : '') +
    '" data-act="cmd" data-val="' + v + '" data-label="' + lab + '" aria-pressed="' + (active === v ? 'true' : 'false') + '">' + lab + '</button>').join('');
}
function ovTempCtlHTML(d) {
  if (!d.temp_dp) return '';
  const {min, max} = ovTempNumbers(d);
  const val = ovTempValue(d);
  return '<div class="temp-ctl">' +
    '<button type="button" class="step-btn" data-act="temp-dec" aria-label="降低温度">−</button>' +
    '<input class="temp-input" type="number" inputmode="decimal" step="1" min="' + min + '" max="' + max + '" value="' + esc(val) + '" aria-label="设定温度" data-aid="' + esc(d.aid) + '">' +
    '<button type="button" class="step-btn" data-act="temp-inc" aria-label="提高温度">+</button>' +
    '<button type="button" class="btn btn-weak btn-set" data-act="temp-set">设温</button>' +
    '</div>' +
    '<div class="field-err" data-role="temp-err" hidden></div>';
}
function deviceCardHTML(d) {
  const rd = ovReadInfo(d);
  const ms = ovMainState(d);
  const pillText = !ms.has ? '—' : (ms.on ? '已开启' : '已关闭');
  const pillCls = !ms.has ? 'muted' : (ms.on ? 'ok' : 'muted');
  return '<article class="dev-card" data-aid="' + esc(d.aid) + '">' +
    '<div class="dev-top"><span class="dev-ic">' + icon(ovTypeIconName(d.type), 20) + '</span>' +
      '<div class="dev-title"><div class="dev-name">' + esc(d.name || d.aid) + '</div>' +
      '<div class="dev-sub">' + esc(ovDevSub(d)) + '</div></div>' +
      '<span class="status-pill ' + pillCls + '" data-role="state-pill"></span></div>' +
    '<div class="dev-read"><div class="read-label" data-role="read-label">' + esc(rd.label) + '</div>' +
      '<div class="read-line"><span class="read-value" data-role="read-value">' + esc(rd.value) + '</span>' +
      '<span class="mode-chips" data-role="mode-chips"></span></div></div>' +
    '<div class="dev-ctl"><div class="seg" role="group" aria-label="开关控制">' + ovSegBtns(d) + '</div>' + ovTempCtlHTML(d) + '</div>' +
    '<div class="dev-error" data-role="dev-error" role="alert" hidden></div>' +
    '<div class="dev-raw" data-role="raw"></div>' +
    '</article>';
}

function ovApplyBusy(card, d) {
  const b = state.ov.busy[d.aid];
  const controls = card.querySelectorAll('button, input');
  if (b) {
    controls.forEach(el => { el.disabled = true; });
    let sel = null;
    if (b.act === 'cmd') sel = card.querySelector('[data-act="cmd"][data-val="' + b.val + '"]');
    else sel = card.querySelector('[data-act="' + b.act + '"]');
    if (sel) sel.textContent = '发送中…';
    return;
  }
  controls.forEach(el => { el.disabled = false; });
  card.querySelectorAll('[data-label]').forEach(el => { el.textContent = el.getAttribute('data-label'); });
  const ts = card.querySelector('[data-act="temp-set"]');
  if (ts) ts.textContent = '设温';
  // 输入不合法时设温禁用 + 错误文案
  const inp = card.querySelector('.temp-input');
  if (inp) {
    const msg = ovTempMsg(d, inp.value);
    const err = card.querySelector('[data-role="temp-err"]');
    const touched = !!state.ov.tempTouched[d.aid];
    if (err) {
      err.textContent = touched ? msg : '';
      err.hidden = !(touched && msg);
    }
    if (ts) ts.disabled = !!msg;
    inp.setAttribute('aria-invalid', msg ? 'true' : 'false');
  }
}

function ovSyncCard(card, d) {
  const st = d.state || {};
  const ms = ovMainState(d);
  const pill = card.querySelector('[data-role="state-pill"]');
  if (pill) {
    pill.className = 'status-pill ' + (!ms.has ? 'muted' : (ms.on ? 'ok' : 'muted'));
    pill.innerHTML = '<span class="dot ' + (!ms.has ? 'dot-muted' : (ms.on ? 'dot-ok' : 'dot-muted')) + '"></span>' +
      (!ms.has ? '—' : (ms.on ? '已开启' : '已关闭'));
  }
  const rd = ovReadInfo(d);
  const lab = card.querySelector('[data-role="read-label"]');
  const val = card.querySelector('[data-role="read-value"]');
  if (lab) lab.textContent = rd.label;
  if (val) val.textContent = rd.value;
  const chips = card.querySelector('[data-role="mode-chips"]');
  if (chips) chips.innerHTML = ovModeChipsHTML(st);
  const raw = card.querySelector('[data-role="raw"]');
  if (raw) { const t = rawStateText(st); raw.textContent = t; raw.hidden = !t; }
  const active = ovStateActionVal(d);
  card.querySelectorAll('.seg-btn[data-act="cmd"]').forEach(b => {
    const on = b.getAttribute('data-val') === active;
    b.classList.toggle('is-active', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  const inp = card.querySelector('.temp-input');
  if (inp) {
    const focused = document.activeElement === inp;
    if (!focused && !Object.prototype.hasOwnProperty.call(state.ov.tempEdits, d.aid)) {
      const tv = hasVal(st, d.temp_dp) ? valText(st[d.temp_dp]) : '';
      if (inp.value !== tv) inp.value = tv;
    }
  }
  const de = card.querySelector('[data-role="dev-error"]');
  if (de) { const msg = state.ov.devErr[d.aid] || ''; de.textContent = msg; de.hidden = !msg; }
  ovApplyBusy(card, d);
}

function syncDeviceCards() {
  const s = state.status;
  if (!s) return;
  const byAid = {};
  (s.devices || []).forEach(d => { byAid[d.aid] = d; });
  $$('#ovDevices .dev-card').forEach(card => {
    const d = byAid[card.getAttribute('data-aid')];
    if (d) ovSyncCard(card, d);
  });
}

function renderDeviceCards() {
  const grid = document.getElementById('ovDevices');
  if (!grid) return;
  const all = (state.status && state.status.devices) || [];
  const list = ovFilteredDevices();
  if (!all.length) {
    grid.innerHTML = '<div class="empty-state"><h3>还没有设备</h3><p>去扫描设备，或手动添加一台。</p>' +
      '<div class="empty-actions"><a class="btn btn-secondary" href="#/scan" data-nav>扫描设备</a>' +
      '<a class="btn btn-primary" href="#/bridges?add=1" data-nav>添加设备</a></div></div>';
    grid.setAttribute('aria-busy', 'false');
    return;
  }
  if (!list.length) {
    grid.innerHTML = '<div class="inline-empty">该筛选下没有设备</div>';
    grid.setAttribute('aria-busy', 'false');
    return;
  }
  grid.innerHTML = list.map(deviceCardHTML).join('');
  grid.setAttribute('aria-busy', 'false');
  syncDeviceCards();
}

const LOG_RE = /^(?:\d{4}-\d{2}-\d{2} )?(\d{2}:\d{2}:\d{2})(?:[,.]\d+)?\s+(\w+)\s+\[([^\]]+)\]\s?(.*)$/;
function parseLogLine(line) {
  const m = LOG_RE.exec(String(line || ''));
  if (!m) return {time: '', level: 'INFO', mod: '', msg: String(line || '')};
  let lv = String(m[2] || 'INFO').toUpperCase();
  if (lv === 'WARNING') lv = 'WARN';
  if (lv === 'CRITICAL' || lv === 'FATAL') lv = 'ERROR';
  if (lv !== 'INFO' && lv !== 'WARN' && lv !== 'ERROR') lv = 'INFO';
  return {time: m[1], level: lv, mod: m[3], msg: m[4]};
}
function ovLogs(all) {
  const logs = Array.isArray(all) ? all : [];
  if (state.ov.logFilter === 'warn') return logs.filter(l => {
    const lv = parseLogLine(l).level;
    return lv === 'WARN' || lv === 'ERROR';
  });
  return logs.slice(-150);
}
function paintLogFilters() {
  const el = document.getElementById('logFilters');
  if (!el) return;
  el.innerHTML = [['all', '全部'], ['warn', '警告以上']].map(([k, label]) =>
    '<button type="button" class="chip' + (state.ov.logFilter === k ? ' active' : '') +
    '" data-log-filter="' + k + '" aria-pressed="' + (state.ov.logFilter === k ? 'true' : 'false') + '">' + label + '</button>').join('');
}
function paintLogs() {
  const sc = document.getElementById('logScroll');
  if (!sc) return;
  const logs = (state.status && state.status.logs) || [];
  const filtered = ovLogs(logs);
  const sig = JSON.stringify([state.ov.logFilter, logs]);
  if (sig === state.ov.logSig) {
    const latest = document.getElementById('logLatest');
    if (latest) latest.hidden = state.ov.logStick;
    return;
  }
  state.ov.logSig = sig;
  const oldTop = sc.scrollTop;
  const lines = filtered.length ? filtered.map(l => {
    const p = parseLogLine(l);
    return '<div class="log-line"><span class="log-time">' + esc(p.time) + '</span>' +
      '<span class="log-level lv-' + p.level.toLowerCase() + '">' + p.level + '</span>' +
      '<span class="log-mod">' + esc(p.mod) + '</span>' +
      '<span class="log-msg">' + esc(p.msg) + '</span></div>';
  }).join('') : '<div class="log-empty">暂无日志</div>';
  const box = document.getElementById('logLines');
  if (box) box.innerHTML = lines;
  if (state.ov.logStick) sc.scrollTop = sc.scrollHeight;
  else sc.scrollTop = oldTop;
  const latest = document.getElementById('logLatest');
  if (latest) latest.hidden = state.ov.logStick;
}

function paintOverviewBanner() {
  const el = document.getElementById('ovBanner');
  if (!el) return;
  if (!state.statusErr) { el.innerHTML = ''; return; }
  const prev = state.statusAt ? '（上次成功 ' + tsOfDate(state.statusAt) + '）' : '';
  el.innerHTML = bannerHTML('err', esc(state.statusErr) + prev,
    '<button type="button" class="btn btn-secondary btn-sm" data-action="ov-retry">重试</button>');
}

function paintOverview() {
  const page = document.getElementById('page-overview');
  if (!page) return;
  const live = document.getElementById('ovLiveTime');
  if (live) live.textContent = nowSS();
  paintOverviewBanner();
  if (!state.status) {
    const l = document.getElementById('ovLoading');
    if (l) l.hidden = !!state.statusErr;
    const g = document.getElementById('ovDevices');
    if (g && state.statusErr) g.setAttribute('aria-busy', 'false');
    return;
  }
  const s = state.status;
  const devs = s.devices || [];
  applySidebar(s);
  const grid = document.getElementById('linkGrid');
  if (grid) grid.innerHTML = ovLinkCards(s).join('');
  const cnt = document.getElementById('ovDevCount');
  if (cnt) cnt.textContent = devs.length + ' 台';
  const loading = document.getElementById('ovLoading');
  if (loading) loading.hidden = true;
  const filters = document.getElementById('ovFilters');
  if (filters) filters.innerHTML = ovFilterChipsHTML();
  const sig = JSON.stringify(devs.map(d => [d.aid, d.name, d.type, d.transport, d.state_dp || '', d.temp_dp || '', d.temp_min, d.temp_max, d.module || '', d.cid || '']));
  if (state.ov.devSig !== sig || state.ov.devFilter !== state.ov.filter) {
    state.ov.devSig = sig; state.ov.devFilter = state.ov.filter;
    renderDeviceCards();
  } else {
    syncDeviceCards();
  }
  paintLogFilters();
  paintLogs();
}

async function fetchStatus() {
  const seq = ++state.statusToken;
  try {
    const r = await apiJson('/api/status', {}, 8000);
    if (seq < state.statusToken) return;
    if (!r.httpOk || !r.data || !r.data.links) throw new Error('bad status');
    state.status = r.data;
    state.statusAt = Date.now();
    state.statusErr = '';
    applySidebar(r.data);
    if (state.route === 'overview') paintOverview();
    else if (state.route === 'bemfa') bemfaOnStatus(r.data);
  } catch (e) {
    if (seq < state.statusToken) return;
    state.statusErr = '无法连接控制台，正在重试…';
    if (state.route === 'overview') paintOverview();
    else if (state.route === 'bemfa') bemfaOnStatus(state.status, true);
  }
}

function initOverview(token) {
  state.ov.devSig = '';
  state.ov.devFilter = '';
  state.ov.logSig = '';
  state.ov.logStick = true;
  document.getElementById('view').innerHTML = overviewMarkup();
  if (state.status) paintOverview();
  fetchStatus();
  state.statusTimer = setInterval(() => {
    if (state.route === 'overview') fetchStatus();
  }, 3000);
}

function ovRetryOrRefresh() { fetchStatus(); }

function ovSendCommand(aid, act, val) {
  const s = state.status;
  if (!s) return;
  const d = (s.devices || []).find(x => x.aid === aid);
  if (!d || state.ov.busy[aid]) return;
  state.ov.busy[aid] = {act, val: val || null};
  state.ov.devErr[aid] = '';
  syncDeviceCards();
  const name = d.name || aid;
  let dp, value, toastMsg;
  if (act === 'cmd') {
    dp = String(d.state_dp);
    value = String(val);
    if (d.type === 'curtain') toastMsg = '已发送：' + name + ' ' + (val === 'open' ? '开' : val === 'close' ? '关' : '停');
    else toastMsg = '已发送：' + name + ' ' + (val === 'true' ? '开' : '关');
  } else if (act === 'temp-set') {
    const card = document.querySelector('#ovDevices .dev-card[data-aid="' + (window.CSS && CSS.escape ? CSS.escape(aid) : aid) + '"]');
    const inp = card ? card.querySelector('.temp-input') : null;
    const raw = inp ? inp.value : ovTempValue(d);
    const msg = ovTempMsg(d, raw);
    if (msg) { delete state.ov.busy[aid]; syncDeviceCards(); return; }
    dp = String(d.temp_dp);
    value = String(Number(raw));
    toastMsg = '已发送：' + name + ' 设温 ' + value + '°C';
  } else { delete state.ov.busy[aid]; return; }
  (async () => {
    let ok = false, msg = '';
    try {
      const r = await apiJson('/api/cmd', {method: 'POST', body: JSON.stringify({aid, dp, value})}, 12000);
      ok = !!(r.httpOk && r.data && r.data.ok);
      if (!ok) msg = r.data && r.data.msg ? String(r.data.msg) : '';
    } catch (e) { msg = ''; }
    delete state.ov.busy[aid];
    if (ok) {
      state.ov.devErr[aid] = '';
      if (act === 'temp-set') {
        delete state.ov.tempEdits[aid]; delete state.ov.tempTouched[aid]; delete state.ov.tempErr[aid];
      }
      toast(toastMsg, 'ok');
      syncDeviceCards();
      await fetchStatus();
    } else {
      state.ov.devErr[aid] = '操作失败：' + (msg ? msg : '网关未响应，请稍后重试');
      syncDeviceCards();
    }
  })();
}

function handleOverviewClick(e) {
  const f = e.target.closest('[data-ov-filter]');
  if (f) {
    state.ov.filter = f.getAttribute('data-ov-filter');
    state.ov.devFilter = '';
    paintOverview();
    return;
  }
  const lf = e.target.closest('[data-log-filter]');
  if (lf) {
    state.ov.logFilter = lf.getAttribute('data-log-filter');
    state.ov.logSig = '';
    paintLogFilters();
    paintLogs();
    return;
  }
  const ctl = e.target.closest('[data-act]');
  if (ctl) {
    const card = ctl.closest('.dev-card');
    if (!card) return;
    const aid = card.getAttribute('data-aid');
    const s = state.status;
    const d = s && (s.devices || []).find(x => x.aid === aid);
    if (!d || state.ov.busy[aid]) return;
    const act = ctl.getAttribute('data-act');
    if (act === 'cmd') { ovSendCommand(aid, 'cmd', ctl.getAttribute('data-val')); return; }
    if (act === 'temp-set') { ovSendCommand(aid, 'temp-set', null); return; }
    if (act === 'temp-dec' || act === 'temp-inc') {
      const inp = card.querySelector('.temp-input');
      if (!inp) return;
      const {min, max} = ovTempNumbers(d);
      let n = Number(inp.value);
      if (inp.value === '' || !Number.isFinite(n)) n = Number(ovTempValue(d));
      if (!Number.isFinite(n)) n = min;
      n = Math.min(max, Math.max(min, n));
      n = act === 'temp-inc' ? Math.min(max, n + 1) : Math.max(min, n - 1);
      inp.value = String(n);
      state.ov.tempEdits[aid] = String(n);
      state.ov.tempTouched[aid] = true;
      state.ov.tempErr[aid] = '';
      syncDeviceCards();
      return;
    }
    return;
  }
  const actEl = e.target.closest('[data-action]');
  if (!actEl) return;
  const action = actEl.getAttribute('data-action');
  if (action === 'ov-refresh' || action === 'ov-retry') { fetchStatus(); return; }
  if (action === 'log-copy') {
    const logs = (state.status && state.status.logs) || [];
    const text = ovLogs(logs).join('\n');
    copyText(text);
    return;
  }
  if (action === 'log-latest') {
    const sc = document.getElementById('logScroll');
    if (sc) sc.scrollTop = sc.scrollHeight;
    state.ov.logStick = true;
    const latest = document.getElementById('logLatest');
    if (latest) latest.hidden = true;
    return;
  }
}

function handleOverviewInput(e) {
  const inp = e.target.closest('.temp-input');
  if (!inp) return;
  const card = inp.closest('.dev-card');
  const aid = card ? card.getAttribute('data-aid') : inp.getAttribute('data-aid');
  state.ov.tempEdits[aid] = inp.value;
  state.ov.tempTouched[aid] = true;
  const d = state.status && (state.status.devices || []).find(x => x.aid === aid);
  if (!d) return;
  const msg = ovTempMsg(d, inp.value);
  const err = card.querySelector('[data-role="temp-err"]');
  if (err) { err.textContent = msg; err.hidden = !msg; }
  const btn = card.querySelector('[data-act="temp-set"]');
  if (btn) btn.disabled = !!msg || !!state.ov.busy[aid];
  inp.setAttribute('aria-invalid', msg ? 'true' : 'false');
}

function handleLogScroll(e) {
  const sc = e.target;
  if (!sc || sc.id !== 'logScroll') return;
  const near = sc.scrollHeight - sc.scrollTop - sc.clientHeight <= 20;
  state.ov.logStick = near;
  const latest = document.getElementById('logLatest');
  if (latest) latest.hidden = near;
}

function copyText(text) {
  const done = () => toast('已复制当前日志', 'ok');
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
  } else fallbackCopy(text, done);
}
function fallbackCopy(text, done) {
  try {
    const ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select(); document.execCommand('copy');
    document.body.removeChild(ta); done();
  } catch (e) { toast('复制失败', 'err'); }
}

/* ================= 扫描设备 ================= */
let scanStarting = false;

function scanPillHTML(snap) {
  if (!snap) return '<span class="pill"><span class="dot dot-muted"></span>正在读取快照…</span>';
  const ts = snap.finished_at ? hhmmss(snap.finished_at) : '';
  if (snap.status === 'idle') return '<span class="pill"><span class="dot dot-muted"></span>尚未扫描</span>';
  if (snap.status === 'running') return '<span class="pill pill-accent"><span class="dot dot-accent"></span>正在扫描…</span>';
  if (snap.status === 'done') return '<span class="pill pill-ok"><span class="dot dot-ok"></span>扫描完成' + (ts ? ' · ' + ts : '') + '</span>';
  if (snap.status === 'partial') return '<span class="pill pill-warn"><span class="dot dot-warn"></span>部分结果' + (ts ? ' · ' + ts : '') + '</span>';
  return '<span class="pill pill-err"><span class="dot dot-err"></span>扫描失败</span>';
}

function scanFrameHTML() {
  return '<div class="page" id="page-scan">' +
    pageHead('扫描设备', '发现已接入中枢网关的 Zigbee 子设备与 KNX 模块，并与桥接表比对。',
      '<span id="scanPill"></span>') +
    '<div id="scanBody"></div>' +
  '</div>';
}

function scanReadonlyBar() {
  return bannerHTML('info', '只读扫描：不修改配置，不会发起 Zigbee 配网，也不会扫描 KNX 总线。');
}

function scanSourceLines(snap) {
  const src = snap.sources || {};
  const z = src.zigbee || {}, k = src.knx || {};
  let out = '';
  if (z.ok === false) out += '<div class="scan-source"><span class="dot dot-err"></span>Zigbee · 读取失败' + (z.error ? ' · ' + esc(z.error) : '') + '</div>';
  else out += '<div class="scan-source"><span class="dot ' + (z.ok ? 'dot-ok' : 'dot-muted') + '"></span>Zigbee · ' + (z.count || 0) + ' 个 · ' + (z.ok ? '读取正常' : '未读取') + '</div>';
  if (k.ok === false) out += '<div class="scan-source"><span class="dot dot-err"></span>KNX · 读取失败' + (k.error ? ' · ' + esc(k.error) : '') + '</div>';
  else out += '<div class="scan-source"><span class="dot ' + (k.ok ? 'dot-warn' : 'dot-muted') + '"></span>KNX · ' + (k.count || 0) + ' 个 · ' + (k.ok ? '在线状态未知' : '未读取') + '</div>';
  return out;
}

function scanSearchMatch(d, q) {
  if (!q) return true;
  const hay = [d.cid, d.module, d.name, d.id].map(x => String(x || '').toLowerCase()).join(' ');
  return hay.includes(q.toLowerCase());
}
function scanSearchBase(snap) {
  const q = (state.scanView.q || '').trim();
  return (snap.devices || []).filter(d => scanSearchMatch(d, q));
}
function scanCounts(snap) {
  const base = scanSearchBase(snap);
  return {all: base.length, unbridged: base.filter(d => !d.bridged).length,
          bridged: base.filter(d => !!d.bridged).length};
}
function scanFilteredSorted(snap) {
  let arr = scanSearchBase(snap);
  if (state.scanView.filter === 'unbridged') arr = arr.filter(d => !d.bridged);
  else if (state.scanView.filter === 'bridged') arr = arr.filter(d => !!d.bridged);
  arr = arr.slice().sort((a, b) =>
    (a.bridged ? 1 : 0) - (b.bridged ? 1 : 0) ||
    (a.kind === 'zigbee' ? 0 : 1) - (b.kind === 'zigbee' ? 0 : 1) ||
    String(a.id).localeCompare(String(b.id)));
  return arr;
}
function scanFiltersHTML(snap) {
  const c = scanCounts(snap);
  return [['all', '全部'], ['unbridged', '未桥接'], ['bridged', '已桥接']].map(([k, label]) =>
    '<button type="button" class="chip' + (state.scanView.filter === k ? ' active' : '') +
    '" data-scan-filter="' + k + '" aria-pressed="' + (state.scanView.filter === k ? 'true' : 'false') + '">' +
    label + ' ' + c[k] + '</button>').join('');
}
function scanOnlineHTML(online) {
  if (online === true) return '<span class="scan-online"><span class="dot dot-ok"></span>在线</span>';
  if (online === false) return '<span class="scan-online"><span class="dot dot-err"></span>离线</span>';
  return '<span class="scan-online"><span class="dot dot-warn"></span>未知</span>';
}
function scanDpsHTML(d) {
  if (d.error) return '<span class="dps-err">dps 读取失败</span>';
  if (d.dps && typeof d.dps === 'object' && Object.keys(d.dps).length) return '<span class="mono">' + esc(dpsText(d.dps)) + '</span>';
  return '<span class="dim">—</span>';
}
function scanBridgeHTML(d) {
  if (d.bridged && d.aids && d.aids.length) return '<span class="pill pill-accent"><span class="dot dot-accent"></span>已桥接 · ' + esc(d.aids.join('、')) + '</span>';
  return '<span class="pill"><span class="dot dot-muted"></span>未桥接</span>';
}
function scanName(d) {
  return d.name || (d.kind === 'knx' ? '未命名模块' : '未命名子设备');
}
function scanSub(d) {
  if (d.kind === 'knx') return 'KNX · 模块 ' + (d.module || d.id);
  return 'Zigbee · ' + (d.cid || d.id);
}
function scanActionHref(d) {
  if (!d.bridged) {
    const q = new URLSearchParams({prefill: '1', kind: d.kind, id: String(d.id)});
    return '#/bridges?' + q.toString();
  }
  return '#/bridges?select=' + encodeURIComponent((d.aids && d.aids[0]) || '');
}
function scanListHTML(snap) {
  const arr = scanFilteredSorted(snap);
  if (!arr.length) {
    return '<div class="inline-empty">没有匹配的设备</div>';
  }
  const rows = arr.map(d => {
    const href = scanActionHref(d);
    const action = d.bridged
      ? '<a class="scan-action muted" href="' + esc(href) + '">查看 →</a>'
      : '<a class="scan-action" href="' + esc(href) + '">去桥接 →</a>';
    return '<tr>' +
      '<td><div class="scan-devname">' + esc(scanName(d)) + '</div><div class="scan-sub">' + esc(scanSub(d)) + '</div></td>' +
      '<td>' + scanOnlineHTML(d.online) + '</td>' +
      '<td>' + scanBridgeHTML(d) + '</td>' +
      '<td>' + scanDpsHTML(d) + '</td>' +
      '<td>' + action + '</td>' +
      '</tr>';
  }).join('');
  return '<div class="scan-table-wrap"><table class="scan-table">' +
    '<thead><tr><th>设备</th><th>在线</th><th>桥接</th><th>DPS 读数</th><th>操作</th></tr></thead>' +
    '<tbody>' + rows + '</tbody></table></div>';
}
function updateScanResultsDom() {
  const snap = state.scan;
  if (!snap) return;
  const f = document.getElementById('scanFilters');
  if (f) f.innerHTML = scanFiltersHTML(snap);
  const w = document.getElementById('scanListWrap');
  if (w) w.innerHTML = scanListHTML(snap);
}
function scanPartialBanner(snap) {
  const src = snap.sources || {};
  const failed = ['knx', 'zigbee'].filter(k => src[k] && src[k].ok === false);
  let text;
  if (failed.length) {
    const k = failed[0];
    const label = k === 'knx' ? 'KNX' : 'Zigbee';
    const other = k === 'knx' ? 'Zigbee' : 'KNX';
    const err = (src[k] && src[k].error) || '未知错误';
    text = '部分结果：' + label + ' 读取失败 — ' + esc(err) + '。' + other + ' 的结果仍然可用。';
  } else {
    text = '部分结果：部分子设备 DPS 读取失败；在线条目与其它结果仍然可用。';
  }
  const details = (snap.errors && snap.errors.length)
    ? '<details><summary>错误详情</summary><ul>' + snap.errors.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul></details>'
    : '';
  return bannerHTML('warn', text + details);
}
function scanErrorDetails(snap) {
  const e = (snap && snap.errors) || [];
  if (!e.length) return '';
  return '<details class="scan-err-details"><summary>错误详情</summary><ul>' + e.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul></details>';
}

function scanDoneHTML(snap) {
  const devs = snap.devices || [];
  if (!devs.length) {
    return scanReadonlyBar() + '<div class="empty-state scan-empty"><h3>没有发现已接入的设备</h3>' +
      '<p>网关已响应，但没有 Zigbee 子设备或 KNX 模块。确认设备已接入网关后再试。</p>' +
      '<div class="empty-actions"><button type="button" class="btn btn-primary" data-action="scan-rescan">重新扫描</button></div></div>';
  }
  const bridged = devs.filter(d => d.bridged).length;
  const unbridged = devs.length - bridged;
  const partial = snap.status === 'partial';
  const scanTime = snap.finished_at ? hhmmss(snap.finished_at) : '—';
  const dur = (Number(snap.duration_ms || 0) / 1000).toFixed(1);
  const top = (partial ? scanPartialBanner(snap) : '') +
    '<div class="block-head scan-result-head"><div><h2 class="section-h">扫描结果</h2>' +
      '<div class="caption">上次扫描 ' + scanTime + ' · 用时 ' + dur + ' 秒 · 仅保存在内存，重启后清空</div></div>' +
      '<button type="button" class="btn btn-primary" data-action="scan-rescan">' + icon('refresh', 15) + (partial ? '重新扫描全部' : '重新扫描') + '</button></div>' +
    '<div class="scan-summary">' +
      '<div><div class="cs-k">已接入设备</div><div class="cs-v">' + devs.length + '</div></div>' +
      '<div><div class="cs-k">已桥接</div><div class="cs-v">' + bridged + '</div></div>' +
      '<div><div class="cs-k">未桥接</div><div class="cs-v accent">' + unbridged + '</div></div>' +
      '<div class="scan-source-lines">' + scanSourceLines(snap) + '</div>' +
    '</div>' +
    '<div class="scan-filter-row">' +
      '<div class="chips scan-filters" id="scanFilters">' + scanFiltersHTML(snap) + '</div>' +
      '<input id="scanSearch" class="input scan-search" type="search" placeholder="搜索 cid、模块或名称" aria-label="搜索 cid、模块或名称" value="' + esc(state.scanView.q) + '">' +
    '</div>' +
    '<div id="scanListWrap">' + scanListHTML(snap) + '</div>' +
    '<p class="footnote">在线 = 网关明确回报；KNX 未返回在线字段时显示「未知」，不按离线处理。DPS 只展示读数，不猜语义。</p>';
  return scanReadonlyBar() + top;
}

function scanRunningHTML(snap) {
  return scanReadonlyBar() +
    '<div class="card-panel scan-running"><h2 class="section-h">正在扫描…</h2>' +
      '<p class="sub">依次读取 KNX 模块与 Zigbee 子设备。预计 45–60 秒，可离开本页。</p>' +
      '<div class="scan-timer mono" aria-live="polite">' + fmtElapsed(snap.started_at) + '</div>' +
      '<button type="button" class="btn btn-primary" disabled>扫描中…</button>' +
    '</div>';
}

function paintScan() {
  const page = document.getElementById('page-scan');
  if (!page) return;
  const pill = document.getElementById('scanPill');
  if (pill) pill.innerHTML = scanPillHTML(state.scan);
  const body = document.getElementById('scanBody');
  if (!body) return;
  const errBanner = state.scanErr ? bannerHTML('err', esc(state.scanErr),
    '<button type="button" class="btn btn-secondary btn-sm" data-action="scan-reload">重试</button>') : '';
  const snap = state.scan;
  if (!snap) {
    body.innerHTML = errBanner || (scanReadonlyBar() + '<div class="loading-block">正在读取扫描快照…</div>');
    return;
  }
  let inner = '';
  if (snap.status === 'idle') {
    inner = '<div class="empty-state scan-empty"><h3>尚未扫描</h3>' +
      '<p>点击开始扫描，查看网关里已经接入的 Zigbee 子设备与 KNX 模块。</p>' +
      '<div class="caption">只读 · 不会修改配置</div>' +
      '<div class="empty-actions"><button type="button" class="btn btn-primary" data-action="scan-start">' + icon('scan', 16) + '开始扫描</button></div></div>';
    body.innerHTML = errBanner + scanReadonlyBar() + inner;
  } else if (snap.status === 'running') {
    body.innerHTML = errBanner + scanRunningHTML(snap);
  } else if (snap.status === 'error') {
    inner = '<div class="empty-state scan-empty"><h3>扫描失败</h3>' +
      '<p>网关无响应，或返回内容无法识别。请检查参数设置里的 gateway.host。</p>' +
      scanErrorDetails(snap) +
      '<div class="empty-actions"><button type="button" class="btn btn-primary" data-action="scan-retry">重试</button></div></div>';
    body.innerHTML = errBanner + scanReadonlyBar() + inner;
  } else if (snap.status === 'done' || snap.status === 'partial') {
    body.innerHTML = errBanner + scanDoneHTML(snap);
  } else {
    body.innerHTML = errBanner + scanReadonlyBar() + '<div class="loading-block">正在读取扫描快照…</div>';
  }
}

async function scanFetchSnapshot() {
  const token = state.pageToken;
  try {
    const r = await apiJson('/api/scan', {}, 5000);
    if (state.route !== 'scan' || token !== state.pageToken) return;
    if (!r.httpOk || !r.data) throw new Error('bad scan');
    state.scan = r.data;
    state.scanErr = '';
    state.scanLoading = false;
    paintScan();
    ensureScanPolling();
  } catch (e) {
    if (state.route !== 'scan' || token !== state.pageToken) return;
    state.scanErr = '读取扫描结果失败，正在重试…';
    state.scanLoading = false;
    paintScan();
    if (!state.scanRetry && !state.scanPoll) {
      state.scanRetry = setTimeout(() => {
        state.scanRetry = null;
        if (state.route === 'scan') scanFetchSnapshot();
      }, 2000);
    }
  }
}

function ensureScanPolling() {
  if (state.route !== 'scan' || !state.scan || state.scan.status !== 'running') {
    if (state.scanPoll) { clearInterval(state.scanPoll); state.scanPoll = null; }
    return;
  }
  if (!state.scanPoll) {
    state.scanPoll = setInterval(() => {
      if (state.route === 'scan') scanFetchSnapshot();
    }, 1000);
  }
}

function initScan(token) {
  document.getElementById('view').innerHTML = scanFrameHTML();
  paintScan();
  scanFetchSnapshot();
}

async function startScan() {
  if (scanStarting) return;
  if (state.scan && state.scan.status === 'running') return;
  scanStarting = true;
  try {
    const r = await apiJson('/api/scan', {method: 'POST'}, 10000);
    if (state.route !== 'scan') return;
    if (r.httpOk && r.data && r.data.status) {
      state.scan = r.data;
      state.scanErr = '';
      state.scanView = {filter: 'all', q: ''};
      paintScan();
      ensureScanPolling();
    } else {
      state.scanErr = '扫描启动失败，请重试。';
      paintScan();
    }
  } catch (e) {
    if (state.route === 'scan') {
      state.scanErr = '扫描启动失败，请重试。';
      paintScan();
    }
  } finally {
    scanStarting = false;
  }
}

function handleScanClick(e) {
  const f = e.target.closest('[data-scan-filter]');
  if (f) {
    state.scanView.filter = f.getAttribute('data-scan-filter');
    updateScanResultsDom();
    return;
  }
  const a = e.target.closest('[data-action]');
  if (!a) return;
  const act = a.getAttribute('data-action');
  if (act === 'scan-start' || act === 'scan-rescan' || act === 'scan-retry') { startScan(); return; }
  if (act === 'scan-reload') { scanFetchSnapshot(); return; }
}

function handleScanInput(e) {
  if (e.target && e.target.id === 'scanSearch') {
    state.scanView.q = e.target.value;
    updateScanResultsDom();
  }
}

/* ================= 桥接设置 ================= */
const BR_TYPES = [['ac', '空调 · ac'], ['thermostat', '地暖 · thermostat'], ['freshair', '新风 · freshair'], ['light', '灯 · light'], ['curtain', '窗帘 · curtain']];
const BR_TYPE_TEXT = {ac: '空调', thermostat: '地暖', freshair: '新风', light: '灯', curtain: '窗帘'};

function bridgeFromApi(d) {
  const k = (d && d.knx && typeof d.knx === 'object') ? d.knx : null;
  const transport = k ? 'knx' : 'zigbee';
  const knxRows = transport === 'knx' ? Object.keys(k).map(kk => ({
    dp: String(kk), addr: String((k[kk] && k[kk].addr) || ''), type: Number((k[kk] && k[kk].type) || 0)
  })) : [];
  return {
    aid: d.aid === undefined || d.aid === null ? '' : String(d.aid),
    name: d.name === undefined || d.name === null ? '' : String(d.name),
    type: d.type || 'light', transport,
    module: d.module === undefined || d.module === null ? '' : String(d.module),
    state_dp: d.state_dp === undefined || d.state_dp === null ? '' : String(d.state_dp),
    temp_dp: d.temp_dp === undefined || d.temp_dp === null ? '' : String(d.temp_dp),
    temp_min: d.temp_min === undefined || d.temp_min === null ? '' : d.temp_min,
    temp_max: d.temp_max === undefined || d.temp_max === null ? '' : d.temp_max,
    cid: d.cid === undefined || d.cid === null ? '' : String(d.cid),
    dp: d.dp === undefined || d.dp === null ? '' : String(d.dp),
    knxRows,
    _origAid: d.aid === undefined || d.aid === null ? '' : String(d.aid),
    _fromScan: false, _candidateDps: null, _prefillId: ''
  };
}
function bridgeToApi(m) {
  const out = {aid: String(m.aid || '').trim(), name: String(m.name || '').trim(), type: m.type || 'light'};
  if (m.transport === 'knx') {
    out.module = String(m.module || '').trim();
    out.state_dp = String(m.state_dp || '').trim() || '1';
    const knx = {};
    (m.knxRows || []).forEach(r => {
      const dp = String(r.dp || '').trim();
      if (!dp) return;
      knx[dp] = {addr: String(r.addr || '').trim(), type: Number(r.type)};
    });
    out.knx = knx;
  } else {
    out.cid = String(m.cid || '').trim();
    out.dp = String(m.dp || '').trim();
    out.state_dp = String(m.state_dp || '').trim() || out.dp;
  }
  const td = String(m.temp_dp || '').trim();
  if (td) {
    out.temp_dp = td;
    out.temp_min = Number(m.temp_min);
    out.temp_max = Number(m.temp_max);
  }
  return out;
}
function bridgeSerial(m) {
  return JSON.stringify([String(m.aid || ''), String(m.name || ''), m.type || 'light', m.transport,
    String(m.module || ''), String(m.state_dp || ''), String(m.temp_dp || ''),
    String(m.temp_min === null || m.temp_min === undefined ? '' : m.temp_min),
    String(m.temp_max === null || m.temp_max === undefined ? '' : m.temp_max),
    String(m.cid || ''), String(m.dp || ''),
    (m.knxRows || []).map(r => [String(r.dp || ''), String(r.addr || ''), Number(r.type)])]);
}
function bridgeComputeDirty() {
  const a = state.br.devices, b = state.br.baseline;
  if (a.length !== b.length) return true;
  for (let i = 0; i < a.length; i++) if (bridgeSerial(a[i]) !== bridgeSerial(b[i])) return true;
  return false;
}
function bridgeSubtitle(m) {
  if (m.transport === 'knx') return 'aid ' + (m.aid || '—') + ' · KNX · 模块 ' + (m.module || '—');
  return 'aid ' + (m.aid || '—') + ' · Zigbee · ' + (m.cid || '—');
}
function bridgeSummary() {
  const ds = state.br.devices || [];
  const counts = {};
  ds.forEach(m => { counts[m.type] = (counts[m.type] || 0) + 1; });
  const labels = [['ac', '空调'], ['thermostat', '地暖'], ['freshair', '新风'], ['light', '灯'], ['curtain', '窗帘']];
  const parts = [ds.length + ' 台'];
  labels.forEach(([k, label]) => { if (counts[k]) parts.push(counts[k] + ' ' + label); });
  return parts.join(' · ');
}
function bridgeListItemsHTML() {
  const q = (state.br.search || '').trim().toLowerCase();
  const list = [];
  (state.br.devices || []).forEach((m, i) => {
    if (q && !((m.aid || '').toLowerCase().includes(q) || (m.name || '').toLowerCase().includes(q))) return;
    list.push(i);
  });
  if (!list.length) return '<div class="br-empty-list">没有匹配的设备</div>';
  return list.map(i => {
    const m = state.br.devices[i];
    return '<button type="button" class="dev-item' + (i === state.br.sel ? ' active' : '') +
      '" data-br-select="' + i + '" aria-pressed="' + (i === state.br.sel ? 'true' : 'false') + '">' +
      '<div class="dev-item-name">' + esc((m.name || '').trim() || '未命名设备') + '</div>' +
      '<div class="dev-item-sub">' + esc((m.aid || '—') + ' · ' + (m.transport === 'knx' ? 'KNX' : 'Zigbee')) + '</div>' +
      '</button>';
  }).join('');
}
function bridgeMobileOptions() {
  return (state.br.devices || []).map((m, i) =>
    '<option value="' + i + '"' + (i === state.br.sel ? ' selected' : '') + '>' +
    esc(((m.name || '').trim() || '未命名设备') + ' · ' + (m.aid || '未命名')) + '</option>').join('');
}

function brField(key, label, inputHtml, hintHtml) {
  return '<div class="field" data-field="' + esc(key) + '"><div class="field-top"><label class="field-label">' + esc(label) + '</label></div>' +
    inputHtml + (hintHtml || '') + '<div class="field-err" data-role="field-err"></div></div>';
}
function bridgeEditorHTML() {
  const i = state.br.sel;
  const m = state.br.devices[i];
  if (!m) {
    return '<div class="br-editor" id="brEditor"><div class="empty-state"><h3>还没有设备</h3>' +
      '<p>点击「添加设备」创建一条桥接配置，或去扫描设备。</p>' +
      '<div class="empty-actions"><button type="button" class="btn btn-primary" data-action="br-add">添加设备</button>' +
      '<a class="btn btn-secondary" href="#/scan" data-nav>扫描设备</a></div></div></div>';
  }
  const isKnx = m.transport === 'knx';
  const ro = m._fromScan ? ' readonly aria-readonly="true"' : '';
  const typeOptions = BR_TYPES.map(([v, lab]) => '<option value="' + v + '"' + (m.type === v ? ' selected' : '') + '>' + esc(lab) + '</option>').join('');
  const rows = (m.knxRows || []).map((r, j) => {
    const opts = [[0, '开关 · 0'], [1, '枚举 · 1'], [2, '数值 · 2']].map(([v, lab]) =>
      '<option value="' + v + '"' + (Number(r.type) === v ? ' selected' : '') + '>' + esc(lab) + '</option>').join('');
    return '<div class="knx-row" data-krow="' + j + '">' +
      '<input class="input knx-dp" data-f="knx.' + j + '.dp" value="' + esc(r.dp) + '" inputmode="numeric" aria-label="KNX DP">' +
      '<input class="input knx-addr" data-f="knx.' + j + '.addr" value="' + esc(r.addr) + '" placeholder="12/1/0" aria-label="KNX 地址">' +
      '<select class="input knx-type" data-f="knx.' + j + '.type" aria-label="KNX 类型">' + opts + '</select>' +
      '<button type="button" class="knx-del" data-action="br-knx-del" data-row="' + j + '" aria-label="删除映射">' + icon('x', 16) + '</button>' +
      '</div>';
  }).join('');
  let cand = '';
  if (m._fromScan && m._candidateDps && Object.keys(m._candidateDps).length) {
    cand = '<div class="field-hint">候选 DPS（仅展示，不自动映射）：</div><div class="prefill-chips">' +
      sortedDps(m._candidateDps).map(k => '<span class="chip-static">' + esc(k + '=' + valText(m._candidateDps[k])) + '</span>').join('') + '</div>';
  }
  const knxBlock = isKnx
    ? '<section class="editor-section" id="brKnxSection">' +
        '<div class="block-head"><h3 class="section-h">KNX 映射 <span class="caption">' + (m.knxRows || []).length + ' 条</span></h3></div>' +
        '<div class="knx-head"><span>DP</span><span>KNX 地址</span><span>类型</span><span></span></div>' +
        '<div class="knx-table">' + rows + '</div>' +
        '<div id="brKnxErrors"></div>' +
        '<button type="button" class="add-map" data-action="br-knx-add">+ 添加映射</button>' +
        '<p class="field-hint">type：0 开关 · 1 枚举 · 2 数值。addr 格式：12/1/0（段/段/段）。</p>' +
      '</section>'
    : '<section class="editor-section">' +
        '<h3>Zigbee</h3>' +
        '<div class="field-grid grid-2">' +
          brField('cid', 'cid', '<input class="input" id="br-cid" data-f="cid" value="' + esc(m.cid) + '"' + ro + ' placeholder="Zigbee 节点 id" autocomplete="off">') +
          brField('dp', 'dp', '<input class="input" id="br-dp" data-f="dp" value="' + esc(m.dp) + '" inputmode="numeric" placeholder="例如 25" autocomplete="off">') +
        '</div>' + cand +
      '</section>';
  return '<div class="br-editor" id="brEditor">' +
    '<div class="editor-top"><div><h2 class="editor-title" id="brEditorName">' + esc((m.name || '').trim() || '新设备') + '</h2>' +
      '<div class="editor-sub" id="brEditorSub">' + esc(bridgeSubtitle(m)) + '</div></div>' +
      '<button type="button" class="btn btn-danger-text" data-action="br-delete">删除设备</button></div>' +
    '<div class="field-hint warn" id="brWarn" hidden></div>' +
    '<section class="editor-section" style="border-top:0;padding-top:0;margin-top:0"><h3>基本信息</h3>' +
      '<div class="field-grid grid-2">' +
        brField('name', '名称', '<input class="input" id="br-name" data-f="name" value="' + esc(m.name) + '" autocomplete="off">') +
        brField('aid', 'aid', '<input class="input" id="br-aid" data-f="aid" value="' + esc(m.aid) + '" autocomplete="off">' +
          '<div class="field-hint" id="brAidHint" hidden>修改 aid 会改变 HA 实体 topic。</div>') +
      '</div>' +
      '<div class="field-grid grid-2" style="margin-top:12px">' +
        brField('type', '类型', '<select class="input" id="br-type" data-f="type">' + typeOptions + '</select>') +
        '<div class="field"><div class="field-top"><span class="field-label">传输</span></div>' +
          '<div class="seg" role="group" aria-label="传输">' +
            '<button type="button" class="seg-btn' + (isKnx ? ' is-active' : '') + '" data-br-transport="knx" aria-pressed="' + (isKnx ? 'true' : 'false') + '">KNX</button>' +
            '<button type="button" class="seg-btn' + (!isKnx ? ' is-active' : '') + '" data-br-transport="zigbee" aria-pressed="' + (!isKnx ? 'true' : 'false') + '">Zigbee</button>' +
          '</div></div>' +
      '</div>' +
    '</section>' +
    '<section class="editor-section"><h3>状态与温度</h3>' +
      '<div class="field-grid grid-4">' +
        brField('state_dp', 'state_dp', '<input class="input" id="br-state-dp" data-f="state_dp" value="' + esc(m.state_dp) + '" inputmode="numeric" autocomplete="off">') +
        brField('temp_dp', 'temp_dp', '<input class="input" id="br-temp-dp" data-f="temp_dp" value="' + esc(m.temp_dp) + '" inputmode="numeric" autocomplete="off">') +
        brField('temp_min', 'temp_min', '<input class="input" id="br-temp-min" data-f="temp_min" value="' + esc(m.temp_min) + '" inputmode="numeric" autocomplete="off">') +
        brField('temp_max', 'temp_max', '<input class="input" id="br-temp-max" data-f="temp_max" value="' + esc(m.temp_max) + '" inputmode="numeric" autocomplete="off">') +
      '</div>' +
    '</section>' +
    (isKnx ? '<section class="editor-section"><h3>网关模块</h3>' +
      '<div class="field-grid grid-2">' + brField('module', 'module', '<input class="input" id="br-module" data-f="module" value="' + esc(m.module) + '"' + ro + ' inputmode="numeric" autocomplete="off">') + '</div></section>' : '') +
    knxBlock +
    '<div class="br-footer"><span id="brDirtyText" class="dirty-off"></span>' +
      '<div class="savebar-actions">' +
        '<button type="button" class="btn btn-text" data-action="br-undo">撤销</button>' +
        '<button type="button" class="btn btn-primary" id="brSaveBtn" data-action="br-save">保存更改</button>' +
      '</div></div>' +
    '<p class="footnote br-footnote">保存前会确认：YAML 注释与排版会丢失（已自动备份 config.yaml.bak）。修改 aid 会改变 HA 实体 topic；保存后需重启容器生效。</p>' +
  '</div>';
}

function bridgeNoticeHTML() {
  const b = state.br;
  let out = '';
  if (b.success) {
    const warn = (b.warnings && b.warnings.length)
      ? '<div class="field-hint warn" style="margin-top:6px">' + b.warnings.map(x => esc(x)).join('<br>') + '</div>' : '';
    out += bannerHTML('ok', '<span>' + esc(b.success) + '</span>' + warn,
      '<button type="button" class="btn btn-text" data-action="dismiss-bridge-success">知道了</button>');
  }
  if (b.conflict) {
    out += bannerHTML('warn', '配置已被其他页面修改，你的更改未保存。',
      '<button type="button" class="btn btn-secondary btn-sm" data-action="br-reload-conflict">重新载入最新配置</button>');
  }
  if (b.notice) out += bannerHTML(b.notice.kind || 'err', b.notice.body || '', b.notice.actions || '');
  if (!b.writable && !(b.notice && b.notice.kind === 'err')) out += bannerHTML('err', esc(READONLY_TEXT));
  const m = b.devices[b.sel];
  if (m && m._fromScan) {
    out += bannerHTML('info', '已从扫描带入 ' + esc(m.transport === 'knx' ? ('KNX 模块 ' + (m.module || m._prefillId || '')) : ('Zigbee 设备 ' + (m.cid || m._prefillId || ''))));
  }
  return out;
}

function renderBridge() {
  if (state.route !== 'bridges') return;
  const b = state.br;
  const view = document.getElementById('view');
  if (b.loading) {
    view.innerHTML = '<div class="page" id="page-bridges">' + pageHead('桥接设置', 'config.devices · 把网关里的设备映射成可以控制、可以自动化的 aid。', '') +
      '<div class="loading-block">正在读取 config.yaml…</div></div>';
    return;
  }
  if (b.error) {
    view.innerHTML = '<div class="page" id="page-bridges">' + pageHead('桥接设置', 'config.devices · 把网关里的设备映射成可以控制、可以自动化的 aid。', '') +
      bannerHTML('err', esc(b.error), '<button type="button" class="btn btn-secondary btn-sm" data-action="br-retry-load">重试</button>') + '</div>';
    return;
  }
  const listHtml = bridgeListItemsHTML();
  const m = b.devices[b.sel];
  view.innerHTML = '<div class="page" id="page-bridges">' +
    pageHead('桥接设置', 'config.devices · 把网关里的设备映射成可以控制、可以自动化的 aid。',
      '<span class="pill">' + b.devices.length + ' 台设备</span>') +
    '<div id="brNotice">' + bridgeNoticeHTML() + '</div>' +
    '<div class="br-layout">' +
      '<aside class="br-aside">' +
        '<div class="br-aside-head"><h2>设备列表 <span class="count-pill">' + b.devices.length + '</span></h2>' +
          '<button type="button" class="btn btn-weak btn-sm" data-action="br-add">' + icon('plus', 13) + '添加设备</button></div>' +
        '<input class="input br-search" id="brSearch" type="search" placeholder="搜索 aid 或名称" aria-label="搜索 aid 或名称" value="' + esc(b.search) + '">' +
        '<div id="brList">' + listHtml + '</div>' +
        '<div class="br-list-foot">' + esc(bridgeSummary()) + '</div>' +
      '</aside>' +
      '<div class="br-main">' +
        '<div class="mobile-pick"><label class="sr-only" for="brMobileSelect">选择设备</label>' +
          '<select class="input" id="brMobileSelect" data-br-mobile-select>' + bridgeMobileOptions() + '</select>' +
          '<button type="button" class="btn btn-weak" data-action="br-add">' + icon('plus', 14) + '添加设备</button></div>' +
        bridgeEditorHTML() +
      '</div>' +
    '</div></div>';
  bridgeUpdateChrome();
  bridgeApplyErrors();
}

function bridgeValidateAll() {
  const devices = state.br.devices || [];
  const errs = [], warns = [];
  const ids = {};
  const cidCount = {};
  devices.forEach(m => { const c = String(m.cid || '').trim(); if (m.transport !== 'knx' && c) cidCount[c] = (cidCount[c] || 0) + 1; });
  devices.forEach((m, i) => {
    const aid = String(m.aid || '').trim();
    if (!aid || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$/.test(aid)) {
      errs.push({i, field: 'aid', msg: 'aid 只能包含字母、数字、- 和 _，且不能包含空格（最长 48 位）。'});
    } else if (Object.prototype.hasOwnProperty.call(ids, aid)) {
      errs.push({i, field: 'aid', msg: 'aid 不能重复。'});
    } else ids[aid] = i;
    if (!String(m.name || '').trim()) errs.push({i, field: 'name', msg: '请填写设备名称。'});
    if (!['ac', 'thermostat', 'freshair', 'light', 'curtain'].includes(String(m.type || '')))
      errs.push({i, field: 'type', msg: '设备类型无效。'});
    if (m.transport === 'knx') {
      const rows = m.knxRows || [];
      if (!rows.length) errs.push({i, field: 'knx', msg: '请至少添加一条 KNX 映射。'});
      const seen = {};
      rows.forEach((r, j) => {
        const dp = String(r.dp || '').trim();
        if (!dp) errs.push({i, field: 'knx.' + j + '.dp', msg: '请填写 DP。'});
        else if (!/^\d+$/.test(dp)) errs.push({i, field: 'knx.' + j + '.dp', msg: 'DP 必须是数字字符串。'});
        else if (seen[dp]) errs.push({i, field: 'knx.' + j + '.dp', msg: 'DP 重复：' + dp + '。'});
        if (dp) seen[dp] = true;
        const addr = String(r.addr || '').trim();
        if (!/^\d+\/\d+\/\d+$/.test(addr)) errs.push({i, field: 'knx.' + j + '.addr', msg: 'KNX 地址格式应为「段/段/段」，例如 12/1/0。'});
        if (![0, 1, 2].includes(Number(r.type))) errs.push({i, field: 'knx.' + j + '.type', msg: 'type 只能是 0（开关）、1（枚举）或 2（数值）。'});
      });
      const keys = new Set(rows.map(r => String(r.dp || '').trim()).filter(Boolean));
      if (rows.length) {
        if (!keys.has(String(m.state_dp || '').trim())) errs.push({i, field: 'state_dp', msg: 'state_dp 必须是 KNX 映射里的 DP 键。'});
        const td = String(m.temp_dp || '').trim();
        if (td && !keys.has(td)) errs.push({i, field: 'temp_dp', msg: 'temp_dp 必须是 KNX 映射里的 DP 键。'});
      }
    } else {
      if (!String(m.cid || '').trim()) errs.push({i, field: 'cid', msg: '请填写 cid（Zigbee 节点 id）。'});
      if (!/^\d+$/.test(String(m.dp || '').trim())) errs.push({i, field: 'dp', msg: 'dp 必须是数字字符串，例如 25。'});
      const sd = String(m.state_dp || '').trim();
      if (sd && !/^\d+$/.test(sd)) errs.push({i, field: 'state_dp', msg: 'state_dp 必须是数字字符串。'});
      const td = String(m.temp_dp || '').trim();
      if (td && !/^\d+$/.test(td)) errs.push({i, field: 'temp_dp', msg: 'temp_dp 必须是数字字符串。'});
      const c = String(m.cid || '').trim();
      if (c && cidCount[c] > 1) warns.push({i, field: 'cid', msg: '同一 cid 已被 ' + cidCount[c] + ' 个 aid 使用，确认是否多回路。'});
    }
    const td = String(m.temp_dp || '').trim();
    if (td) {
      const mnRaw = m.temp_min, mxRaw = m.temp_max;
      const mn = mnRaw === '' || mnRaw === null || mnRaw === undefined ? NaN : Number(mnRaw);
      const mx = mxRaw === '' || mxRaw === null || mxRaw === undefined ? NaN : Number(mxRaw);
      if (!Number.isInteger(mn) || !Number.isInteger(mx) || mn < 0 || mx > 50 || mn >= mx)
        errs.push({i, field: 'temp_min', msg: '温度范围需满足 0 ≤ 最低 < 最高 ≤ 50。'});
    }
    const orig = m._origAid;
    if (orig && String(m.aid || '').trim() && orig !== String(m.aid || '').trim()) {
      (state.br.topics || []).forEach(t => {
        if (t && t.device === orig) errs.push({i, field: 'aid', msg: '主题 ' + t.topic + ' 还绑定着旧 aid，请先到巴法云主题改绑。'});
      });
    }
  });
  return {errors: errs, warnings: warns};
}

function bridgeFindKnxRowIndex(dp) {
  const m = state.br.devices[state.br.sel];
  if (!m) return -1;
  return (m.knxRows || []).findIndex(r => String(r.dp || '').trim() === String(dp || '').trim());
}
function bridgeMapServerErrors(sel) {
  const out = {};
  (state.br.serverErrors || []).forEach(se => {
    if (!se || !se.field) return;
    const mt = /^devices\[(\d+)\]\.(.+)$/.exec(se.field);
    if (mt && Number(mt[1]) === sel) {
      let f = mt[2];
      if (f === 'knx') { (out.knx = out.knx || []).push(se.msg || ''); return; }
      const mk = /^knx\.([^.]+)(?:\.(addr|type|dp))?$/.exec(f);
      if (mk) {
        const j = bridgeFindKnxRowIndex(mk[1]);
        if (j >= 0) f = 'knx.' + j + '.' + (mk[2] || 'dp');
        else f = 'knx';
      }
      (out[f] = out[f] || []).push(se.msg || '');
    }
  });
  return out;
}
function bridgeApplyErrors() {
  if (state.route !== 'bridges') return;
  const b = state.br, sel = b.sel, m = b.devices[sel];
  if (!m) return;
  const v = bridgeValidateAll();
  const local = v.errors.filter(e => e.i === sel && (b.showAll || b.touched[e.field]));
  const smap = bridgeMapServerErrors(sel);
  const map = {};
  local.forEach(e => { (map[e.field] = map[e.field] || []).push(e.msg); });
  Object.keys(smap).forEach(k => { map[k] = (map[k] || []).concat(smap[k]); });
  $$('#brEditor [data-field]').forEach(el => {
    const f = el.getAttribute('data-field');
    const msgs = map[f] || [];
    el.classList.toggle('has-error', !!msgs);
    const er = el.querySelector('.field-err');
    if (er) { er.textContent = msgs.join(' '); er.classList.toggle('show', !!msgs); }
  });
  const rowErrs = [];
  Object.keys(map).forEach(k => {
    if (/^knx\.\d+\./.test(k)) rowErrs.push(...map[k]);
  });
  const ke = document.getElementById('brKnxErrors');
  if (ke) ke.innerHTML = rowErrs.length ? rowErrs.map(x => '<div class="field-err show">' + esc(x) + '</div>').join('') : '';
  const mapErr = map.knx || [];
  const knxSection = document.getElementById('brKnxSection');
  if (knxSection) {
    let el = document.getElementById('brKnxMapErr');
    if (!el) { el = document.createElement('div'); el.id = 'brKnxMapErr'; el.className = 'field-err'; knxSection.insertBefore(el, knxSection.firstChild); }
    el.textContent = mapErr.join(' ');
    el.classList.toggle('show', !!mapErr);
  }
  const ws = v.warnings.filter(w => w.i === sel);
  const we = document.getElementById('brWarn');
  if (we) { we.hidden = !ws.length; we.textContent = ws.map(w => w.msg).join(' '); }
  const aidHint = document.getElementById('brAidHint');
  if (aidHint) aidHint.hidden = !(m._origAid && String(m.aid || '').trim() !== m._origAid);
  bridgeUpdateChrome();
}

function bridgeUpdateChrome() {
  if (state.route !== 'bridges') return;
  const b = state.br;
  b.dirty = bridgeComputeDirty();
  const dt = document.getElementById('brDirtyText');
  if (dt) {
    dt.className = b.dirty ? 'dirty' : 'dirty-off';
    dt.textContent = b.dirty ? '● 有未保存的更改' : '没有未保存的更改';
  }
  const sb = document.getElementById('brSaveBtn');
  const m = b.devices[b.sel];
  const prefillBlocked = !!(m && m._fromScan && (!String(m.aid || '').trim() || !String(m.name || '').trim()));
  if (sb) {
    sb.disabled = !b.dirty || !!b.saving || !!b.conflict || !b.writable || prefillBlocked;
    sb.textContent = b.saving ? '保存中…' : '保存更改';
  }
  const undo = document.querySelector('[data-action="br-undo"]');
  if (undo) undo.disabled = !b.dirty || !!b.saving;
  const title = document.getElementById('brEditorName');
  if (title && m) title.textContent = (m.name || '').trim() || '新设备';
  const sub = document.getElementById('brEditorSub');
  if (sub && m) sub.textContent = bridgeSubtitle(m);
  const aidHint = document.getElementById('brAidHint');
  if (aidHint && m) aidHint.hidden = !(m._origAid && String(m.aid || '').trim() !== m._origAid);
}

function refreshBridgeListDom() {
  const list = document.getElementById('brList');
  if (list) list.innerHTML = bridgeListItemsHTML();
  const ms = document.getElementById('brMobileSelect');
  if (ms) ms.innerHTML = bridgeMobileOptions();
}

async function bridgeAdd() {
  if (bridgeComputeDirty()) {
    const r = await confirmModal({title: '放弃未保存的更改？', message: '添加新设备会丢弃当前未保存的更改。', confirmText: '放弃并添加', cancelText: '取消', danger: true});
    if (r !== 'confirm') return;
    state.br.devices = deepCopy(state.br.baseline);
    state.br.sel = 0;
  }
  state.br.devices.push({aid: '', name: '', type: 'light', transport: 'zigbee', module: '', state_dp: '', temp_dp: '', temp_min: '', temp_max: '', cid: '', dp: '', knxRows: [], _origAid: '', _fromScan: false, _candidateDps: null});
  state.br.sel = state.br.devices.length - 1;
  state.br.search = '';
  state.br.touched = {}; state.br.showAll = false; state.br.serverErrors = []; state.br.notice = null;
  renderBridge();
}

async function bridgeTrySelect(index) {
  index = Number(index);
  if (!Number.isFinite(index) || index === state.br.sel || index < 0 || index >= state.br.devices.length) return;
  if (bridgeComputeDirty()) {
    const r = await confirmModal({title: '放弃未保存的更改？', message: '切换设备会丢弃当前未保存的更改。', confirmText: '放弃并切换', cancelText: '取消', danger: true});
    if (r !== 'confirm') { renderBridge(); return; }
    const targetAid = state.br.devices[index] && state.br.devices[index].aid;
    state.br.devices = deepCopy(state.br.baseline);
    const ni = state.br.devices.findIndex(x => x.aid === targetAid);
    state.br.sel = ni >= 0 ? ni : 0;
  } else state.br.sel = index;
  state.br.touched = {}; state.br.showAll = false; state.br.serverErrors = []; state.br.notice = null;
  renderBridge();
}

async function bridgeSwitchTransport(tr) {
  const i = state.br.sel, m = state.br.devices[i];
  if (!m || m.transport === tr) return;
  const r = await confirmModal({title: '切换传输会清空另一侧的映射字段。', message: '确认切换传输？', confirmText: '确认切换', cancelText: '取消', danger: true});
  if (r !== 'confirm') return;
  if (tr === 'knx') { m.transport = 'knx'; m.cid = ''; m.dp = ''; m.knxRows = m.knxRows || []; if (!m.state_dp) m.state_dp = '1'; }
  else { m.transport = 'zigbee'; m.module = ''; m.knxRows = []; if (!m.cid) m.cid = ''; if (!m.dp) m.dp = ''; }
  m._fromScan = false; m._candidateDps = null;
  state.br.touched = {}; state.br.showAll = false; state.br.serverErrors = []; state.br.notice = null;
  renderBridge();
}

async function bridgeDelete() {
  const i = state.br.sel, m = state.br.devices[i];
  if (!m) return;
  const aid = String(m.aid || '').trim() || String(m._origAid || '').trim();
  const refs = (state.br.topics || []).filter(t => t && t.device === aid);
  if (refs.length) {
    const msg = '该设备仍被 ' + refs.length + ' 个巴法云主题引用（' + refs.map(t => t.topic).join('、') + '）。请先改绑或删除这些主题。';
    const r = await confirmModal({title: '无法删除设备', message: msg, confirmText: '去巴法云主题', cancelText: '关闭'});
    if (r === 'confirm') tryNavigate('#/bemfa');
    return;
  }
  const name = String(m.name || '').trim() || '未命名设备';
  const label = name + '（' + (aid || '未填写 aid') + '）';
  const r = await confirmModal({title: '删除 ' + label + '？', message: '该操作只修改本地草稿，保存并重启容器后生效。', confirmText: '删除', cancelText: '取消', danger: true});
  if (r !== 'confirm') return;
  state.br.devices.splice(i, 1);
  state.br.sel = Math.max(0, Math.min(i, state.br.devices.length - 1));
  state.br.touched = {}; state.br.showAll = false; state.br.serverErrors = []; state.br.notice = null;
  renderBridge();
}

function bridgeUndo() {
  state.br.devices = deepCopy(state.br.baseline);
  if (state.br.sel >= state.br.devices.length) state.br.sel = Math.max(0, state.br.devices.length - 1);
  state.br.touched = {}; state.br.showAll = false; state.br.serverErrors = []; state.br.notice = null;
  renderBridge();
}

function bridgeAddKnxRow() {
  const m = state.br.devices[state.br.sel];
  if (!m) return;
  m.knxRows = m.knxRows || [];
  m.knxRows.push({dp: '', addr: '', type: 0});
  state.br.touched = {}; state.br.showAll = false; state.br.serverErrors = [];
  renderBridge();
}
function bridgeDelKnxRow(j) {
  const m = state.br.devices[state.br.sel];
  if (!m || !m.knxRows) return;
  m.knxRows.splice(Number(j), 1);
  state.br.touched = {}; state.br.showAll = false; state.br.serverErrors = [];
  renderBridge();
}

async function bridgeSave() {
  const b = state.br;
  if (b.saving || b.conflict || !b.writable) return;
  b.showAll = true;
  const val = bridgeValidateAll();
  if (val.errors.length) {
    b.notice = {kind: 'err', body: '保存失败：请修正 ' + val.errors.length + ' 个字段。', actions: ''};
    const first = val.errors[0].i;
    if (first !== undefined && first !== b.sel) b.sel = first;
    renderBridge();
    return;
  }
  b.notice = null;
  b.saving = true;
  bridgeUpdateChrome();
  const data = b.devices.map(bridgeToApi);
  const res = await postConfig('devices', b.rev, data);
  b.saving = false;
  if (res.kind === 'cancelled') { bridgeUpdateChrome(); return; }
  if (res.kind === 'success') {
    b.rev = res.res.rev;
    b.devices.forEach(m => { m._origAid = String(m.aid || '').trim(); m._fromScan = false; m._candidateDps = null; m._prefillId = ''; });
    b.baseline = deepCopy(b.devices);
    b.dirty = false; b.showAll = false; b.touched = {}; b.serverErrors = [];
    b.success = '已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。';
    b.warnings = res.res.warnings || [];
    toast('已保存 config.yaml，重启容器后生效。', 'ok');
    renderBridge();
  } else if (res.kind === 'validation') {
    b.serverErrors = res.errors || [];
    b.showAll = true;
    b.notice = {kind: 'err', body: '保存失败：请修正 ' + (res.errors || []).length + ' 个字段。', actions: ''};
    let ni = null;
    (res.errors || []).forEach(se => {
      const m = /^devices\[(\d+)\]\./.exec(se.field || '');
      if (m && ni === null) ni = Number(m[1]);
    });
    if (ni !== null && ni >= 0 && ni < b.devices.length) b.sel = ni;
    renderBridge();
  } else if (res.kind === 'conflict') {
    b.conflict = true;
    b.notice = null;
    renderBridge();
  } else if (res.kind === 'readonly') {
    b.writable = false;
    b.notice = {kind: 'err', body: esc(res.msg || READONLY_TEXT), actions: ''};
    renderBridge();
  } else {
    b.notice = {kind: 'err', body: '保存失败：请求发送失败，你的更改仍在表单里。',
      actions: '<button type="button" class="btn btn-secondary btn-sm" data-action="br-retry-save">重试</button>'};
    renderBridge();
  }
}

function bridgeFieldChanged(target) {
  if (!target) return;
  const b = state.br, i = b.sel, m = b.devices[i];
  if (!m) return;
  const f = target.getAttribute('data-f');
  if (!f) return;
  let key = f;
  if (f.startsWith('knx.')) {
    const parts = f.split('.');
    const j = Number(parts[1]), field = parts[2];
    const r = (m.knxRows || [])[j];
    if (!r) return;
    r[field] = field === 'type' ? Number(target.value) : target.value;
  } else {
    if (f === 'type') m.type = target.value;
    else m[f] = target.value;
    if (f === 'dp' && m.transport !== 'knx' && !String(m.state_dp || '').trim()) {
      m.state_dp = target.value;
      const sd = document.getElementById('br-state-dp');
      if (sd) sd.value = target.value;
    }
  }
  b.touched[f] = true;
  b.serverErrors = [];
  if (b.notice && b.notice.kind === 'err' && !b.writable) { /* keep readonly */ }
  else if (b.notice) b.notice = null;
  b.dirty = bridgeComputeDirty();
  bridgeApplyErrors();
}

function bridgeReloadConflict() {
  (async () => {
    const r = await confirmModal({title: '重新载入最新配置？', message: '将放弃你当前未保存的更改，并重新读取 config.yaml。', confirmText: '重新载入', cancelText: '取消'});
    if (r !== 'confirm') return;
    await bridgeLoadConfig(false);
  })();
}

function bridgeLoadingMarkup() {
  return '<div class="page" id="page-bridges">' + pageHead('桥接设置', 'config.devices · 把网关里的设备映射成可以控制、可以自动化的 aid。', '') +
    '<div class="loading-block">正在读取 config.yaml…</div></div>';
}

async function bridgeApplyQuery(token) {
  const q = state.query;
  if (q.get('add') === '1') {
    state.br.devices.push({aid: '', name: '', type: 'light', transport: 'zigbee', module: '', state_dp: '', temp_dp: '', temp_min: '', temp_max: '', cid: '', dp: '', knxRows: [], _origAid: '', _fromScan: false, _candidateDps: null});
    state.br.sel = state.br.devices.length - 1;
    history.replaceState(null, '', '#/bridges');
    return;
  }
  if (q.get('prefill') === '1') {
    const kind = q.get('kind') === 'knx' ? 'knx' : 'zigbee';
    const id = String(q.get('id') || '');
    let item = null;
    if (state.scan) item = (state.scan.devices || []).find(d => d.kind === kind && String(d.id) === id) || null;
    if (!item && id) {
      try {
        const r = await apiJson('/api/scan', {}, 5000);
        if (state.route !== 'bridges' || token !== state.pageToken) return;
        if (r.httpOk && r.data && r.data.devices) {
          state.scan = r.data;
          item = r.data.devices.find(d => d.kind === kind && String(d.id) === id) || null;
        }
      } catch (e) { /* 候选 dps 拿不到不影响带入 */ }
    }
    const m = {aid: '', name: '', type: kind === 'knx' ? 'ac' : 'light', transport: kind,
      module: kind === 'knx' ? id : '', state_dp: kind === 'knx' ? '1' : '',
      temp_dp: '', temp_min: '', temp_max: '', cid: kind === 'zigbee' ? id : '', dp: '',
      knxRows: [], _origAid: '', _fromScan: true,
      _candidateDps: item ? item.dps : null, _prefillId: id};
    state.br.devices.push(m);
    state.br.sel = state.br.devices.length - 1;
    state.br.search = '';
    history.replaceState(null, '', '#/bridges');
    return;
  }
  if (q.get('select')) {
    const aid = q.get('select');
    const i = state.br.devices.findIndex(m => m.aid === aid);
    if (i >= 0) state.br.sel = i;
    history.replaceState(null, '', '#/bridges');
  }
}

async function bridgeLoadConfig(applyQuery) {
  const token = state.pageToken;
  state.br.loading = true; state.br.error = ''; state.br.loadToken++;
  const my = state.br.loadToken;
  state.br.success = null; state.br.notice = null; state.br.conflict = false; state.br.serverErrors = [];
  state.br.showAll = false; state.br.touched = {}; state.br.search = ''; state.br.warnings = [];
  document.getElementById('view').innerHTML = bridgeLoadingMarkup();
  try {
    const r = await apiJson('/api/config', {}, 10000);
    if (state.route !== 'bridges' || token !== state.pageToken || my !== state.br.loadToken) return;
    if (!r.httpOk || !r.data || !r.data.ok) throw new Error('bad config');
    state.br.rev = r.data.rev || '';
    state.br.writable = !!r.data.writable;
    state.br.topics = r.data.topics || [];
    state.br.devices = (r.data.devices || []).map(bridgeFromApi);
    state.br.baseline = deepCopy(state.br.devices);
    state.br.sel = 0;
    state.br.loading = false;
    if (applyQuery) await bridgeApplyQuery(token);
    renderBridge();
  } catch (e) {
    if (state.route !== 'bridges' || token !== state.pageToken || my !== state.br.loadToken) return;
    state.br.loading = false; state.br.error = '读取配置失败：无法连接控制台，请稍后重试。';
    renderBridge();
  }
}

function initBridges(token) {
  state.br.loadToken = (state.br.loadToken || 0) + 1;
  state.br.loading = true;
  state.br.error = '';
  bridgeLoadConfig(true);
}

function handleBridgeClick(e) {
  const sel = e.target.closest('[data-br-select]');
  if (sel) { bridgeTrySelect(Number(sel.getAttribute('data-br-select'))); return; }
  const tr = e.target.closest('[data-br-transport]');
  if (tr) { bridgeSwitchTransport(tr.getAttribute('data-br-transport')); return; }
  const a = e.target.closest('[data-action]');
  if (!a) return;
  const act = a.getAttribute('data-action');
  if (act === 'br-add') bridgeAdd();
  else if (act === 'br-delete') bridgeDelete();
  else if (act === 'br-undo') bridgeUndo();
  else if (act === 'br-save' || act === 'br-retry-save') bridgeSave();
  else if (act === 'br-knx-add') bridgeAddKnxRow();
  else if (act === 'br-knx-del') bridgeDelKnxRow(a.getAttribute('data-row'));
  else if (act === 'br-reload-conflict') bridgeReloadConflict();
  else if (act === 'br-retry-load') bridgeLoadConfig(true);
  else if (act === 'dismiss-bridge-success') { state.br.success = null; state.br.warnings = []; renderBridge(); }
  e.stopPropagation();
}

function handleBridgeInput(e) {
  const t = e.target;
  if (!t) return;
  if (t.id === 'brSearch') {
    state.br.search = t.value;
    refreshBridgeListDom();
    return;
  }
  if (t.id === 'brMobileSelect') {
    bridgeTrySelect(Number(t.value));
    return;
  }
  if (t.getAttribute && t.getAttribute('data-f')) bridgeFieldChanged(t);
}
function handleBridgeChange(e) {
  const t = e.target;
  if (!t) return;
  if (t.id === 'brMobileSelect') { bridgeTrySelect(Number(t.value)); return; }
  if (t.getAttribute && t.getAttribute('data-f')) bridgeFieldChanged(t);
}

/* ================= 巴法云主题 ================= */
const BM_KINDS = [['ac', '空调 ac'], ['light', '灯 light'], ['switch', '开关 switch'], ['socket', '插座 socket'], ['curtain', '窗帘 curtain'], ['scene', '场景 scene']];
const BM_KIND_CN = {ac: '空调', light: '灯', switch: '开关', socket: '插座', curtain: '窗帘', scene: '场景'};
const BM_SUFFIX = {'001': ['socket', '插座'], '002': ['light', '灯'], '005': ['ac', '空调'], '006': ['switch', '开关'], '009': ['curtain', '窗帘']};

function bemfaLastMap() {
  const m = {};
  const ts = (state.status && state.status.topics) || [];
  ts.forEach(t => { if (t && t.topic !== undefined) m[t.topic] = t.last; });
  return m;
}
function bemfaLastValue(topic) {
  const m = bemfaLastMap();
  return (Object.prototype.hasOwnProperty.call(m, topic) && m[topic] !== null && m[topic] !== undefined) ? String(m[topic]) : '';
}
function bemfaLastCellHTML(topic) {
  const v = bemfaLastValue(topic);
  return '<span class="pill' + (v ? ' pill-ok' : '') + '" data-bm-last="' + esc(topic) + '"><span class="dot ' + (v ? 'dot-ok' : 'dot-muted') + '"></span>' + esc(v || '—') + '</span>';
}
function bemfaFooterText() {
  const ts = state.bm.topics || [];
  let m = 0;
  ts.forEach(t => { if (bemfaLastValue(t.topic)) m++; });
  return ts.length + ' 个主题 · ' + m + ' 条已有最近消息 · 最近消息来自巴法云，on / off 为回写状态。';
}
function bemfaUidConfigured() {
  const b = state.status && state.status.links && state.status.links.bemfa;
  if (!b) return null;
  if (b.enabled) return true;
  return !!(b.uid_mask && b.uid_mask !== '—');
}
function bemfaCredHTML() {
  const conf = bemfaUidConfigured();
  if (conf === false) {
    return bannerHTML('warn', '巴法云未启用：BEMFA_UID 为空。请到 config/secrets.env 里填写后重启容器。');
  }
  if (conf === null) return '<div class="banner banner-info">' + icon('lock', 15) + '<div class="banner-body">正在读取巴法云凭据状态…</div></div>';
  return '<div class="banner banner-info">' + icon('lock', 15) + '<div class="banner-body">BEMFA_UID 已配置（不显示）。凭据在 config/secrets.env 中手改，这里只读。</div></div>';
}
function bemfaPillHTML() {
  const b = state.status && state.status.links && state.status.links.bemfa;
  if (!b) return '<span class="pill"><span class="dot dot-muted"></span>读取状态…</span>';
  if (!b.enabled) return '<span class="pill"><span class="dot dot-muted"></span>未启用</span>';
  const p = (state.bm.params && state.bm.params.bemfa) || {};
  const host = p.server || 'mqtt.bemfa.com', port = p.port === undefined ? 9501 : p.port;
  return '<span class="pill ' + (b.ok ? 'pill-ok' : 'pill-err') + '"><span class="dot ' + (b.ok ? 'dot-ok' : 'dot-err') + '"></span>' +
    esc(host + ':' + port) + ' · ' + (b.ok ? '已连接' : '未连接') + '</span>';
}
function bemfaConnHTML() {
  const b = state.status && state.status.links && state.status.links.bemfa;
  const p = (state.bm.params && state.bm.params.bemfa) || {};
  let line = '<div class="bm-note">正在读取状态…</div>';
  if (b) {
    const ok = !!b.ok && !!b.enabled;
    line = '<div class="bm-conn-line"><span class="dot ' + (ok ? 'dot-ok' : (!b.enabled ? 'dot-muted' : 'dot-err')) + '"></span>' +
      (b.enabled ? (ok ? '已连接' : '未连接') : '未启用') + '</div>' +
      '<div class="mono caption">' + esc((p.server || 'mqtt.bemfa.com') + ':' + (p.port === undefined ? 9501 : p.port)) + '</div>';
  }
  const conf = bemfaUidConfigured();
  return line + '<div class="bm-note">' + icon('lock', 13) + ' ' + (conf ? 'BEMFA_UID 已配置' : conf === false ? 'BEMFA_UID 为空' : 'BEMFA_UID —') + '</div>' +
    '<p class="bm-note">凭据在 config/secrets.env 中手动修改，不在 Web 中显示或编辑。</p>';
}
function bemfaNoticeHTML() {
  const b = state.bm;
  let out = '';
  if (b.success) {
    const warn = (b.warnings && b.warnings.length) ? '<div class="field-hint warn" style="margin-top:6px">' + b.warnings.map(x => esc(x)).join('<br>') + '</div>' : '';
    out += bannerHTML('ok', '<span>' + esc(b.success) + '</span>' + warn,
      '<button type="button" class="btn btn-text" data-action="dismiss-bm-success">知道了</button>');
  }
  if (b.conflict) {
    out += bannerHTML('warn', '配置已被其他页面修改，你的更改未保存。',
      '<button type="button" class="btn btn-secondary btn-sm" data-action="bm-reload-conflict">重新载入最新配置</button>');
  }
  if (b.notice) out += bannerHTML(b.notice.kind || 'err', b.notice.body || '', b.notice.actions || '');
  if (!b.writable && !(b.notice && b.notice.kind === 'err')) out += bannerHTML('err', esc(READONLY_TEXT));
  return out;
}
function bemfaDevName(aid) {
  const d = (state.bm.devices || []).find(x => x.aid === aid);
  return d ? (d.name || aid) : aid;
}
function bemfaTableHTML() {
  const b = state.bm;
  if (!b.topics.length) {
    return '<div class="bm-empty"><h3>还没有巴法云主题</h3><p>添加主题后，小爱 / 米家就能通过巴法云控制设备。</p>' +
      '<button type="button" class="btn btn-primary" data-action="bm-add">添加主题</button></div>';
  }
  const rows = b.topics.map((t, i) => {
    const dpHtml = (t.dp === undefined || t.dp === null || String(t.dp) === '')
      ? '<span class="bm-dp-default" title="使用设备主状态 DP">使用设备主状态 DP</span>'
      : '<span class="mono">' + esc(t.dp) + '</span>';
    const kn = BM_KIND_CN[t.kind] || t.kind || '灯';
    return '<tr>' +
      '<td data-label="主题"><span class="bm-topic">' + esc(t.topic) + '</span></td>' +
      '<td data-label="绑定设备"><div class="bm-devname">' + esc(bemfaDevName(t.device)) + '</div><div class="bm-devaid">' + esc(t.device) + '</div></td>' +
      '<td data-label="类型"><span class="pill">' + esc(kn + ' ' + t.kind) + '</span></td>' +
      '<td data-label="DP">' + dpHtml + '</td>' +
      '<td data-label="最近消息">' + bemfaLastCellHTML(t.topic) + '</td>' +
      '<td data-label="操作"><div class="bm-actions"><button type="button" class="btn btn-text btn-sm" data-action="bm-edit" data-index="' + i + '">编辑</button>' +
        '<button type="button" class="btn btn-danger-text btn-sm" data-action="bm-del" data-index="' + i + '">删除</button></div></td>' +
      '</tr>';
  }).join('');
  return '<div class="bm-head"><h2>主题映射 <span class="count-pill">' + b.topics.length + '</span></h2>' +
    '<button type="button" class="btn btn-weak btn-sm" data-action="bm-add">' + icon('plus', 14) + '添加主题</button></div>' +
    '<table class="bm-table"><colgroup><col class="c-topic"><col class="c-device"><col class="c-kind"><col class="c-dp"><col class="c-last"><col class="c-actions"></colgroup>' +
    '<thead><tr><th>主题</th><th>绑定设备</th><th>类型</th><th>DP</th><th>最近消息</th><th>操作</th></tr></thead><tbody>' + rows + '</tbody></table>' +
    '<p class="caption" id="bmFooter">' + esc(bemfaFooterText()) + '</p>';
}
function bemfaSideHTML() {
  return '<div class="panel"><h3>巴法云连接</h3><div id="bmConnBox">' + bemfaConnHTML() + '</div></div>' +
    '<div class="panel"><h3>主题名后缀规则</h3><div class="bm-rules">' +
      '<span>001 插座</span><span>002 灯</span><span>005 空调</span><span>006 开关</span><span>009 窗帘</span></div>' +
      '<p class="bm-note">后缀与类型不匹配时保存前给出警告。</p></div>' +
    '<div class="panel"><h3>固定行为</h3>' +
      '<p class="bm-note">空调（ac）：开 / 关与设温固定走 dp 1 / 2。</p>' +
      '<p class="bm-note">窗帘（curtain）：dp 填 1，值 open / close / stop。</p>' +
      '<p class="bm-note">dp 留空：使用设备的主状态 DP（state_dp）。</p></div>';
}
function bemfaPageHTML() {
  return '<div class="page" id="page-bemfa">' +
    pageHead('巴法云主题', '小爱 / 米家通过巴法云主题控制设备。主题名最后三位必须是设备类型。', '<span id="bmStatusPill"></span>') +
    '<div id="bmNotice">' + bemfaNoticeHTML() + '</div>' +
    '<div id="bmStatusErr"></div>' +
    '<div id="bmCred">' + bemfaCredHTML() + '</div>' +
    '<div class="bm-layout"><section class="bm-table-wrap">' + bemfaTableHTML() + '</section>' +
      '<aside class="side-panels">' + bemfaSideHTML() + '</aside></div>' +
    '<div class="savebar"><span id="bmDirtyText" class="dirty-off"></span>' +
      '<div class="savebar-actions"><button type="button" class="btn btn-text" data-action="bm-undo">撤销</button>' +
      '<button type="button" class="btn btn-primary" id="bmSaveBtn" data-action="bm-save">保存更改</button></div></div>' +
    '</div>';
}

function bemfaUpdateChrome() {
  if (state.route !== 'bemfa') return;
  const b = state.bm;
  const serial = a => JSON.stringify((a || []).map(t => [String(t.topic || ''), String(t.device || ''), t.kind || 'light', t.dp === undefined || t.dp === null ? '' : String(t.dp)]));
  b.dirty = serial(b.topics) !== serial(b.baseline);
  const dt = document.getElementById('bmDirtyText');
  if (dt) { dt.className = b.dirty ? 'dirty' : 'dirty-off'; dt.textContent = b.dirty ? '● 有未保存的更改' : '没有未保存的更改'; }
  const sb = document.getElementById('bmSaveBtn');
  if (sb) { sb.disabled = !b.dirty || !!b.saving || !!b.conflict || !b.writable; sb.textContent = b.saving ? '保存中…' : '保存更改'; }
  const undo = document.querySelector('[data-action="bm-undo"]');
  if (undo) undo.disabled = !b.dirty || !!b.saving;
}
function bemfaApplyStatusBits() {
  if (state.route !== 'bemfa') return;
  const p = document.getElementById('bmStatusPill'); if (p) p.innerHTML = bemfaPillHTML();
  const c = document.getElementById('bmCred'); if (c) c.innerHTML = bemfaCredHTML();
  const conn = document.getElementById('bmConnBox'); if (conn) conn.innerHTML = bemfaConnHTML();
  $$('[data-bm-last]').forEach(el => {
    const topic = el.getAttribute('data-bm-last');
    const v = bemfaLastValue(topic);
    el.innerHTML = '<span class="dot ' + (v ? 'dot-ok' : 'dot-muted') + '"></span>' + esc(v || '—');
    el.className = 'pill' + (v ? ' pill-ok' : '');
  });
  const foot = document.getElementById('bmFooter'); if (foot) foot.textContent = bemfaFooterText();
  const se = document.getElementById('bmStatusErr');
  if (se) se.innerHTML = state.statusErr ? bannerHTML('err', '状态刷新失败，正在重试…',
    '<button type="button" class="btn btn-secondary btn-sm" data-action="bm-status-retry">重试</button>') : '';
}

function bemfaOnStatus() {
  if (state.route === 'bemfa') bemfaApplyStatusBits();
}

function renderBemfa() {
  if (state.route !== 'bemfa') return;
  const b = state.bm;
  const view = document.getElementById('view');
  if (b.loading) {
    view.innerHTML = '<div class="page" id="page-bemfa">' + pageHead('巴法云主题', '小爱 / 米家通过巴法云主题控制设备。主题名最后三位必须是设备类型。', '') +
      '<div class="loading-block">正在读取 config.yaml…</div></div>';
    return;
  }
  if (b.error) {
    view.innerHTML = '<div class="page" id="page-bemfa">' + pageHead('巴法云主题', '小爱 / 米家通过巴法云主题控制设备。主题名最后三位必须是设备类型。', '') +
      bannerHTML('err', esc(b.error), '<button type="button" class="btn btn-secondary btn-sm" data-action="bm-retry-load">重试</button>') + '</div>';
    return;
  }
  view.innerHTML = bemfaPageHTML();
  bemfaApplyStatusBits();
  bemfaUpdateChrome();
}

async function bemfaSave() {
  const b = state.bm;
  if (b.saving || b.conflict || !b.writable) return;
  b.saving = true; b.notice = null;
  bemfaUpdateChrome();
  const data = b.topics.map(t => {
    const o = {topic: String(t.topic || '').trim(), device: String(t.device || '').trim(), kind: t.kind || 'light'};
    if (t.dp !== undefined && t.dp !== null && String(t.dp).trim() !== '') o.dp = String(t.dp).trim();
    return o;
  });
  const res = await postConfig('topics', b.rev, data);
  b.saving = false;
  if (res.kind === 'cancelled') { bemfaUpdateChrome(); return; }
  if (res.kind === 'success') {
    b.rev = res.res.rev;
    b.baseline = deepCopy(b.topics);
    b.dirty = false; b.success = '已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。';
    b.warnings = res.res.warnings || []; b.notice = null; b.serverErrors = [];
    toast('已保存 config.yaml，重启容器后生效。', 'ok');
    renderBemfa();
  } else if (res.kind === 'validation') {
    b.serverErrors = res.errors || [];
    b.notice = {kind: 'err', body: '保存失败：请修正 ' + (res.errors || []).length + ' 个字段。' +
      '<ul>' + fieldErrorList(res.errors) + '</ul>', actions: ''};
    renderBemfa();
  } else if (res.kind === 'conflict') {
    b.conflict = true; b.notice = null; renderBemfa();
  } else if (res.kind === 'readonly') {
    b.writable = false; b.notice = {kind: 'err', body: esc(res.msg || READONLY_TEXT), actions: ''}; renderBemfa();
  } else {
    b.notice = {kind: 'err', body: '保存失败：请求发送失败，你的更改仍在表单里。',
      actions: '<button type="button" class="btn btn-secondary btn-sm" data-action="bm-retry-save">重试</button>'};
    renderBemfa();
  }
}

function bemfaUndo() {
  state.bm.topics = deepCopy(state.bm.baseline);
  state.bm.notice = null; state.bm.serverErrors = [];
  renderBemfa();
}

function bemfaValidateValues(v, editingIndex) {
  const errors = [];
  const topic = String(v.topic || '').trim();
  const dup = (state.bm.topics || []).some((t, i) => i !== editingIndex && String(t.topic || '').trim() === topic);
  if (!topic || /[\s/+#]/.test(topic) || dup) errors.push({field: 'topic', msg: '主题不能为空、不能包含空白或 / + #，且不能重复。'});
  const dev = String(v.device || '');
  if (!(state.bm.devices || []).some(d => String(d.aid) === dev)) errors.push({field: 'device', msg: '绑定的设备不存在，请重新选择。'});
  const dp = String(v.dp || '').trim();
  if (dp && !/^\d+$/.test(dp)) errors.push({field: 'dp', msg: 'dp 必须是数字字符串或留空。'});
  let warning = '';
  if (topic.length >= 3) {
    const last3 = topic.slice(-3);
    const s = BM_SUFFIX[last3];
    if (s && s[0] !== (v.kind || 'light')) {
      warning = '后缀 ' + last3 + ' 表示' + s[1] + '，与当前类型「' + (v.kind || 'light') + '」不一致。仍可保存，但会先提示。';
    }
  }
  return {errors, warning};
}

function openTopicDialog(index) {
  const editing = index !== undefined && index !== null && index >= 0;
  const cur = editing ? state.bm.topics[index] : {topic: '', device: (state.bm.devices[0] && state.bm.devices[0].aid) || '', kind: 'light', dp: ''};
  const devs = state.bm.devices || [];
  let devOpts = devs.map(d => '<option value="' + esc(d.aid) + '"' + (String(cur.device) === String(d.aid) ? ' selected' : '') + '>' +
    esc((d.name || '') + ' · ' + d.aid) + '</option>').join('');
  if (!devs.some(d => String(d.aid) === String(cur.device))) {
    devOpts = (cur.device ? '<option value="' + esc(cur.device) + '" selected>' + esc(cur.device) + '</option>' : '') + devOpts;
  }
  if (!devOpts) devOpts = '<option value="">（请先添加桥接设备）</option>';
  const kindOpts = BM_KINDS.map(([k, lab]) => '<option value="' + k + '"' + ((cur.kind || 'light') === k ? ' selected' : '') + '>' + esc(lab) + '</option>').join('');
  const d = document.getElementById('dlg');
  if (d.open) d.close();
  d.innerHTML = '<div class="dialog-inner">' +
    '<h3 class="dialog-title">' + (editing ? '编辑主题' : '添加主题') + '</h3>' +
    '<div class="dialog-form">' +
      '<div class="field" data-dfield="topic"><div class="field-top"><label class="field-label" for="td-topic">主题</label></div>' +
        '<input class="input mono" id="td-topic" value="' + esc(cur.topic || '') + '" placeholder="BEDROOM002" autocomplete="off">' +
        '<div class="field-err" id="td-err-topic"></div></div>' +
      '<div class="field" data-dfield="device"><div class="field-top"><label class="field-label" for="td-device">绑定设备</label></div>' +
        '<select class="input" id="td-device">' + devOpts + '</select><div class="field-err" id="td-err-device"></div></div>' +
      '<div class="field" data-dfield="kind"><div class="field-top"><label class="field-label" for="td-kind">类型</label></div>' +
        '<select class="input" id="td-kind">' + kindOpts + '</select></div>' +
      '<div class="field" data-dfield="dp"><div class="field-top"><label class="field-label" for="td-dp">dp（可选）</label></div>' +
        '<input class="input" id="td-dp" value="' + esc(cur.dp === undefined || cur.dp === null ? '' : cur.dp) + '" placeholder="留空 = 设备主状态 dp" inputmode="numeric" autocomplete="off">' +
        '<div class="field-err" id="td-err-dp"></div></div>' +
      '<p class="field-hint">主题名后缀：001 插座 · 002 灯 · 005 空调 · 006 开关 · 009 窗帘。</p>' +
      '<div class="field-hint warn" id="td-warn" hidden></div>' +
    '</div>' +
    '<div class="dialog-actions"><button type="button" class="btn btn-secondary" id="td-cancel">取消</button>' +
      '<button type="button" class="btn btn-primary" id="td-save">保存</button></div></div>';
  const prevFocus = document.activeElement;
  const validateUi = () => {
    const vals = {topic: $('#td-topic').value, device: $('#td-device').value, kind: $('#td-kind').value, dp: $('#td-dp').value};
    const {errors, warning} = bemfaValidateValues(vals, editing ? index : -1);
    const map = {};
    errors.forEach(e => map[e.field] = e.msg);
    ['topic', 'device', 'dp'].forEach(f => {
      const el = document.getElementById('td-err-' + f);
      const fld = d.querySelector('[data-dfield="' + f + '"]');
      if (el) { el.textContent = map[f] || ''; el.classList.toggle('show', !!map[f]); }
      if (fld) fld.classList.toggle('has-error', !!map[f]);
    });
    const w = document.getElementById('td-warn');
    if (w) { w.hidden = !warning; w.textContent = warning; }
    return {vals, errors};
  };
  d.querySelectorAll('#td-topic, #td-device, #td-kind, #td-dp').forEach(el => {
    el.addEventListener('input', validateUi);
    el.addEventListener('change', validateUi);
  });
  document.getElementById('td-cancel').addEventListener('click', () => d.close());
  document.getElementById('td-save').addEventListener('click', () => {
    const {vals, errors} = validateUi();
    if (errors.length) return;
    const obj = {topic: String(vals.topic).trim(), device: String(vals.device), kind: vals.kind || 'light'};
    const dp = String(vals.dp || '').trim();
    if (dp) obj.dp = dp;
    if (editing) state.bm.topics[index] = obj; else state.bm.topics.push(obj);
    state.bm.notice = null;
    d.close();
    renderBemfa();
    if (prevFocus && prevFocus.isConnected) { try { prevFocus.focus(); } catch (e) {} }
  });
  d.addEventListener('close', function onClose() {
    d.removeEventListener('close', onClose);
  }, {once: true});
  d.showModal();
  const fi = document.getElementById('td-topic');
  if (fi) try { fi.focus(); } catch (e) {}
}

function bemfaReloadConflict() {
  (async () => {
    const r = await confirmModal({title: '重新载入最新配置？', message: '将放弃你当前未保存的更改，并重新读取 config.yaml。', confirmText: '重新载入', cancelText: '取消'});
    if (r !== 'confirm') return;
    clearPageTimers();
    initBemfa(state.pageToken);
  })();
}

async function bemfaLoadConfig() {
  const token = state.pageToken;
  const my = ++state.bm.loadToken;
  state.bm.loading = true; state.bm.error = '';
  document.getElementById('view').innerHTML = '<div class="page" id="page-bemfa">' + pageHead('巴法云主题', '小爱 / 米家通过巴法云主题控制设备。主题名最后三位必须是设备类型。', '') +
    '<div class="loading-block">正在读取 config.yaml…</div></div>';
  try {
    const r = await apiJson('/api/config', {}, 10000);
    if (state.route !== 'bemfa' || token !== state.pageToken || my !== state.bm.loadToken) return;
    if (!r.httpOk || !r.data || !r.data.ok) throw new Error('bad config');
    state.bm.rev = r.data.rev || '';
    state.bm.writable = !!r.data.writable;
    state.bm.params = r.data.params || {};
    state.bm.shadowed = r.data.shadowed || {};
    state.bm.devices = r.data.devices || [];
    state.bm.topics = deepCopy(r.data.topics || []);
    state.bm.baseline = deepCopy(state.bm.topics);
    state.bm.loading = false; state.bm.error = '';
    state.bm.success = null; state.bm.notice = null; state.bm.conflict = false; state.bm.serverErrors = []; state.bm.warnings = [];
    renderBemfa();
  } catch (e) {
    if (state.route !== 'bemfa' || token !== state.pageToken || my !== state.bm.loadToken) return;
    state.bm.loading = false; state.bm.error = '读取配置失败：无法连接控制台，请稍后重试。';
    renderBemfa();
    return;
  }
  if (state.route === 'bemfa' && token === state.pageToken) {
    fetchStatus();
    if (state.statusTimer) clearInterval(state.statusTimer);
    state.statusTimer = setInterval(() => { if (state.route === 'bemfa') fetchStatus(); }, 3000);
  }
}

function initBemfa(token) {
  state.bm.loadToken = (state.bm.loadToken || 0) + 1;
  state.bm.loading = true; state.bm.error = '';
  bemfaLoadConfig();
}

function handleBemfaClick(e) {
  const a = e.target.closest('[data-action]');
  if (!a) return;
  const act = a.getAttribute('data-action');
  if (act === 'bm-add') { openTopicDialog(null); return; }
  if (act === 'bm-edit') { openTopicDialog(Number(a.getAttribute('data-index'))); return; }
  if (act === 'bm-del') {
    const i = Number(a.getAttribute('data-index'));
    const t = state.bm.topics[i];
    if (!t) return;
    const name = bemfaDevName(t.device);
    confirmModal({title: '删除主题？', message: '删除 ' + t.topic + ' 后，小爱 / 米家将不再能控制 ' + name + '。保存并重启容器后生效。', confirmText: '删除', cancelText: '取消', danger: true})
      .then(r => { if (r === 'confirm') { state.bm.topics.splice(i, 1); state.bm.notice = null; renderBemfa(); } });
    return;
  }
  if (act === 'bm-undo') { bemfaUndo(); return; }
  if (act === 'bm-save' || act === 'bm-retry-save') { bemfaSave(); return; }
  if (act === 'bm-reload-conflict') { bemfaReloadConflict(); return; }
  if (act === 'bm-retry-load') { clearPageTimers(); initBemfa(state.pageToken); return; }
  if (act === 'bm-status-retry') { fetchStatus(); return; }
  if (act === 'dismiss-bm-success') { state.bm.success = null; state.bm.warnings = []; renderBemfa(); return; }
}

/* ================= 参数设置 ================= */
const ST_FIELDS = {
  'gateway.host': {label: '网关地址'},
  'gateway.poll_interval': {label: 'KNX 轮询间隔', unit: '秒'},
  'tuya.poll_interval': {label: '轮询间隔', unit: '秒'},
  'web.port': {label: '监听端口'},
  'mqtt.host': {label: '主机'},
  'mqtt.port': {label: '端口'},
  'mqtt.base_topic': {label: 'base_topic'},
  'mqtt.discovery_prefix': {label: 'discovery_prefix'},
  'bemfa.server': {label: '服务器'},
  'bemfa.port': {label: '端口'}
};
const ST_ORDER = ['gateway.host', 'gateway.poll_interval', 'tuya.poll_interval', 'web.port', 'mqtt.host', 'mqtt.port', 'mqtt.base_topic', 'mqtt.discovery_prefix', 'bemfa.server', 'bemfa.port'];
const ST_NUM_PREFIX = ['gateway.poll_interval', 'tuya.poll_interval', 'web.port', 'mqtt.port', 'bemfa.port'];

function stGet(params, path) {
  const p = path.split('.');
  if (!params || !params[p[0]]) return '';
  const v = params[p[0]][p[1]];
  return v === undefined || v === null ? '' : String(v);
}
function stSet(params, path, value) {
  const p = path.split('.');
  if (!params[p[0]]) params[p[0]] = {};
  params[p[0]][p[1]] = value;
}
function stHostInvalid(s) {
  s = String(s || '').trim();
  return !s || s.length > 253 || s.includes('://') || s.includes('/') || s.includes(':') || /\s/.test(s) || !/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(s);
}
function stFieldError(path, value) {
  const v = String(value === undefined || value === null ? '' : value).trim();
  if (path === 'gateway.host' || path === 'mqtt.host' || path === 'bemfa.server') {
    if (!v) return '请输入主机地址。';
    if (stHostInvalid(v)) return '主机地址不能包含 http://、端口或路径。';
    return '';
  }
  if (path === 'mqtt.base_topic' || path === 'mqtt.discovery_prefix') {
    return /^[A-Za-z0-9_.-]+$/.test(v) ? '' : '只能使用字母、数字、_ . -，且不能为空。';
  }
  const n = Number(v);
  if (!/^\d+$/.test(v) || !Number.isFinite(n)) {
    if (path === 'gateway.poll_interval' || path === 'tuya.poll_interval') return '轮询间隔需为 2–3600 的整数。';
    return '端口需在 1–65535 之间。';
  }
  if (path === 'gateway.poll_interval' || path === 'tuya.poll_interval') {
    return n >= 2 && n <= 3600 ? '' : '轮询间隔需为 2–3600 的整数。';
  }
  return n >= 1 && n <= 65535 ? '' : '端口需在 1–65535 之间。';
}
function stMessages(path) {
  const r = [];
  if (state.st.serverErrors.some(e => e.field === path)) {
    state.st.serverErrors.forEach(e => { if (e.field === path && e.msg) r.push(e.msg); });
  }
  const showLocal = state.st.showAll || state.st.touched[path];
  if (showLocal) {
    const msg = stFieldError(path, stGet(state.st.params, path));
    if (msg) r.push(msg);
  }
  return r;
}
function stFieldHTML(path) {
  const f = ST_FIELDS[path];
  const val = stGet(state.st.params, path);
  const isNum = ST_NUM_PREFIX.includes(path);
  const unit = f.unit ? '<span class="unit">' + f.unit + '</span>' : '';
  const cls = f.unit ? 'input has-unit' : 'input';
  const fp = path.split('.');
  const sh = state.st.shadowed && state.st.shadowed[path];
  const shHtml = sh ? '<div class="field-hint warn">被 ' + esc(sh.env || '环境变量') + ' 覆盖：保存后不生效（仍使用 ' + esc(sh.value === undefined || sh.value === null ? '' : sh.value) + '）。</div>' : '';
  const extra = path === 'web.port' ? '<div class="field-hint">改端口后需同步 docker-compose.yml 的 ports 映射。</div>' : '';
  return '<div class="field" data-st-field="' + esc(path) + '">' +
    '<div class="field-top"><label class="field-label" for="st-' + path.replace(/\./g, '-') + '">' + esc(f.label) + '</label>' +
    '<span class="field-path">' + esc(path) + '</span></div>' +
    '<div class="input-wrap"><input class="' + cls + '" id="st-' + path.replace(/\./g, '-') + '" data-st-path="' + esc(path) + '" type="text"' +
      (isNum ? ' inputmode="numeric"' : '') + ' value="' + esc(val) + '" autocomplete="off">' + unit + '</div>' +
    extra + shHtml + '<div class="field-err" data-st-err="' + esc(path) + '"></div></div>';
}

function settingsNoticeHTML() {
  const b = state.st;
  let out = '';
  if (b.showAll && b.clientErrorCount) {
    out += bannerHTML('err', '保存失败：请修正 ' + b.clientErrorCount + ' 个字段。');
  }
  if (b.success) {
    const warn = (b.warnings && b.warnings.length) ? '<div class="field-hint warn" style="margin-top:6px">' + b.warnings.map(x => esc(x)).join('<br>') + '</div>' : '';
    out += bannerHTML('ok', '<span>' + esc(b.success) + '</span>' + warn,
      '<button type="button" class="btn btn-text" data-action="dismiss-st-success">知道了</button>');
  }
  if (b.conflict) {
    out += bannerHTML('warn', '配置已被其他页面修改，你的更改未保存。',
      '<button type="button" class="btn btn-secondary btn-sm" data-action="st-reload-conflict">重新载入最新配置</button>');
  }
  if (b.notice) out += bannerHTML(b.notice.kind || 'err', b.notice.body || '', b.notice.actions || '');
  if (!b.writable && !(b.notice && b.notice.kind === 'err')) out += bannerHTML('err', esc(READONLY_TEXT));
  return out;
}

function settingsBodyHTML() {
  return '<section class="block" style="margin-top:14px">' +
    '<div class="panel"><h3>' + icon('server', 15) + ' 网关</h3><p class="p-desc">中枢网关 HTTP 地址与 KNX 状态轮询。</p>' +
      '<div class="field-grid grid-2">' + stFieldHTML('gateway.host') + stFieldHTML('gateway.poll_interval') + '</div></div>' +
    '<div class="cfg-two">' +
      '<div class="panel"><h3>' + icon('zap', 15) + ' Zigbee 轮询</h3><p class="p-desc">涂鸦本地 Zigbee 子设备状态轮询间隔。</p>' +
        '<div class="field-grid">' + stFieldHTML('tuya.poll_interval') + '</div></div>' +
      '<div class="panel"><h3>' + icon('sliders', 15) + ' Web 控制台</h3><p class="p-desc">改端口后需同步 docker-compose.yml 的 ports 映射。</p>' +
        '<div class="field-grid">' + stFieldHTML('web.port') + '</div></div>' +
    '</div>' +
    '<div class="panel"><h3>' + icon('wifi', 15) + ' 本地 MQTT / Home Assistant</h3><p class="p-desc">Mosquitto 地址、HA 自动发现的 topic 前缀。</p>' +
      '<div class="field-grid grid-mqtt">' + stFieldHTML('mqtt.host') + stFieldHTML('mqtt.port') + stFieldHTML('mqtt.base_topic') + stFieldHTML('mqtt.discovery_prefix') + '</div></div>' +
    '<div class="panel"><h3>' + icon('cloud', 15) + ' 巴法云</h3><p class="p-desc">巴法云 MQTT 服务器；BEMFA_UID 属于凭据，不在此处修改。</p>' +
      '<div class="field-grid grid-2">' + stFieldHTML('bemfa.server') + stFieldHTML('bemfa.port') + '</div></div>' +
  '</section>';
}
function settingsSideHTML() {
  const creds = ['GW_USER', 'GW_PASS', 'GW_DEV', 'GW_LOCAL_KEY', 'BEMFA_UID', 'MQTT_USER', 'MQTT_PASS'];
  return '<aside class="side-panels">' +
    '<div class="panel"><h3>' + icon('lock', 15) + ' 凭据（只读）</h3>' +
      '<p class="bm-note">不显示值，也不可通过 Web 修改。在 config/secrets.env 中手动编辑。</p>' +
      '<ul class="cred-list">' + creds.map(c => '<li>' + icon('lock', 12) + esc(c) + '</li>').join('') + '</ul></div>' +
    '<div class="panel"><h3>保存与生效</h3>' +
      '<p class="bm-note">保存只写这 10 个白名单字段；首次保存会确认 YAML 注释将丢失，并自动备份 config.yaml.bak。</p>' +
      '<div class="codeblock">docker compose restart zsh-bridge</div>' +
      '<p class="bm-note">保存后固定提示「重启容器后生效」。</p></div>' +
  '</aside>';
}
function settingsPageHTML() {
  return '<div class="page" id="page-settings">' +
    pageHead('参数设置', 'config.yaml 中的网络与轮询参数。凭据不在这里显示或修改。', '<span class="pill">可写字段 10 项</span>') +
    '<div id="stNotice">' + settingsNoticeHTML() + '</div>' +
    '<div class="cfg-layout"><div>' + settingsBodyHTML() + '</div>' + settingsSideHTML() + '</div>' +
    '<div class="savebar"><span id="stDirtyText" class="dirty-off">没有未保存的更改</span>' +
      '<div class="savebar-actions"><button type="button" class="btn btn-text" id="stUndoBtn" data-action="st-undo">撤销</button>' +
      '<button type="button" class="btn btn-primary" id="stSaveBtn" data-action="st-save">保存参数</button></div></div>' +
    '</div>';
}

function stChangedCount() {
  if (!state.st.params || !state.st.baseline) return 0;
  let n = 0;
  ST_ORDER.forEach(path => { if (String(stGet(state.st.params, path)) !== String(stGet(state.st.baseline, path))) n++; });
  return n;
}
function stUpdateChrome() {
  if (state.route !== 'settings') return;
  const b = state.st;
  b.dirty = stChangedCount() > 0;
  const dt = document.getElementById('stDirtyText');
  const n = stChangedCount();
  if (dt) { dt.className = b.dirty ? 'dirty' : 'dirty-off'; dt.textContent = b.dirty ? '● 有 ' + n + ' 项未保存的更改' : '没有未保存的更改'; }
  const sb = document.getElementById('stSaveBtn');
  if (sb) { sb.disabled = !b.dirty || !!b.saving || !!b.conflict || !b.writable; sb.textContent = b.saving ? '保存中…' : '保存参数'; }
  const undo = document.getElementById('stUndoBtn');
  if (undo) undo.disabled = !b.dirty || !!b.saving;
}
function stApplyErrors() {
  if (state.route !== 'settings') return;
  ST_ORDER.forEach(path => {
    const msgs = stMessages(path);
    const fld = document.querySelector('#page-settings [data-st-field="' + path + '"]');
    if (fld) fld.classList.toggle('has-error', msgs.length > 0);
    const err = document.querySelector('#page-settings [data-st-err="' + path + '"]');
    if (err) { err.textContent = msgs.join(' '); err.classList.toggle('show', msgs.length > 0); }
  });
  stUpdateChrome();
}
function stValidateAll() {
  const errs = [];
  ST_ORDER.forEach(path => {
    const msg = stFieldError(path, stGet(state.st.params, path));
    if (msg) errs.push({field: path, msg});
  });
  return errs;
}
function stPayload() {
  const out = {};
  ST_ORDER.forEach(path => {
    const v = String(stGet(state.st.params, path)).trim();
    stSet(out, path, ST_NUM_PREFIX.includes(path) ? Number(v) : v);
  });
  return out;
}

function renderSettings() {
  if (state.route !== 'settings') return;
  const b = state.st;
  const view = document.getElementById('view');
  if (b.loading) {
    view.innerHTML = '<div class="page" id="page-settings">' + pageHead('参数设置', 'config.yaml 中的网络与轮询参数。凭据不在这里显示或修改。', '<span class="pill">可写字段 10 项</span>') +
      '<div class="loading-block">正在读取 config.yaml…</div></div>';
    return;
  }
  if (b.error) {
    view.innerHTML = '<div class="page" id="page-settings">' + pageHead('参数设置', 'config.yaml 中的网络与轮询参数。凭据不在这里显示或修改。', '<span class="pill">可写字段 10 项</span>') +
      bannerHTML('err', esc(b.error), '<button type="button" class="btn btn-secondary btn-sm" data-action="st-retry-load">重试</button>') + '</div>';
    return;
  }
  view.innerHTML = settingsPageHTML();
  stApplyErrors();
  stUpdateChrome();
}

async function stSave() {
  const b = state.st;
  if (b.saving || b.conflict || !b.writable) return;
  b.showAll = true;
  const errs = stValidateAll();
  b.clientErrorCount = errs.length;
  if (errs.length) {
    b.notice = null;
    stApplyErrors();
    renderSettings();
    return;
  }
  b.saving = true; b.notice = null; b.clientErrorCount = 0;
  stUpdateChrome();
  const payload = stPayload();
  const res = await postConfig('params', b.rev, payload);
  b.saving = false;
  if (res.kind === 'cancelled') { stUpdateChrome(); return; }
  if (res.kind === 'success') {
    b.rev = res.res.rev; b.params = deepCopy(payload); b.baseline = deepCopy(payload);
    b.dirty = false; b.success = '已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。';
    b.warnings = res.res.warnings || []; b.notice = null; b.serverErrors = []; b.showAll = false; b.touched = {};
    toast('已保存 config.yaml，重启容器后生效。', 'ok');
    renderSettings();
  } else if (res.kind === 'validation') {
    b.serverErrors = res.errors || [];
    b.notice = {kind: 'err', body: '保存失败：请修正 ' + (res.errors || []).length + ' 个字段。', actions: ''};
    renderSettings();
  } else if (res.kind === 'conflict') {
    b.conflict = true; b.notice = null; renderSettings();
  } else if (res.kind === 'readonly') {
    b.writable = false; b.notice = {kind: 'err', body: esc(res.msg || READONLY_TEXT), actions: ''}; renderSettings();
  } else if (res.kind === 'io') {
    b.notice = {kind: 'err', body: '保存失败：请求发送失败，你的更改仍在表单里。',
      actions: '<button type="button" class="btn btn-secondary btn-sm" data-action="st-retry-save">重试</button>'};
    renderSettings();
  }
}

function stUndo() {
  state.st.params = deepCopy(state.st.baseline);
  state.st.touched = {}; state.st.showAll = false; state.st.serverErrors = []; state.st.notice = null; state.st.clientErrorCount = 0;
  renderSettings();
}

function stReloadConflict() {
  (async () => {
    const r = await confirmModal({title: '重新载入最新配置？', message: '将放弃你当前未保存的更改，并重新读取 config.yaml。', confirmText: '重新载入', cancelText: '取消'});
    if (r !== 'confirm') return;
    clearPageTimers();
    initSettings(state.pageToken);
  })();
}

async function stLoadConfig() {
  const token = state.pageToken;
  const my = ++state.st.loadToken;
  state.st.loading = true; state.st.error = '';
  document.getElementById('view').innerHTML = '<div class="page" id="page-settings">' + pageHead('参数设置', 'config.yaml 中的网络与轮询参数。凭据不在这里显示或修改。', '<span class="pill">可写字段 10 项</span>') +
    '<div class="loading-block">正在读取 config.yaml…</div></div>';
  try {
    const r = await apiJson('/api/config', {}, 10000);
    if (state.route !== 'settings' || token !== state.pageToken || my !== state.st.loadToken) return;
    if (!r.httpOk || !r.data || !r.data.ok) throw new Error('bad config');
    state.st.rev = r.data.rev || '';
    state.st.writable = !!r.data.writable;
    state.st.shadowed = r.data.shadowed || {};
    state.st.params = deepCopy(r.data.params || {});
    state.st.baseline = deepCopy(state.st.params);
    state.st.loading = false; state.st.error = '';
    state.st.success = null; state.st.notice = null; state.st.conflict = false; state.st.serverErrors = []; state.st.warnings = [];
    state.st.showAll = false; state.st.touched = {}; state.st.clientErrorCount = 0;
    renderSettings();
  } catch (e) {
    if (state.route !== 'settings' || token !== state.pageToken || my !== state.st.loadToken) return;
    state.st.loading = false; state.st.error = '读取配置失败：无法连接控制台，请稍后重试。';
    renderSettings();
  }
}

function initSettings(token) {
  state.st.loadToken = (state.st.loadToken || 0) + 1;
  state.st.loading = true; state.st.error = '';
  stLoadConfig();
}

function handleSettingsClick(e) {
  const a = e.target.closest('[data-action]');
  if (!a) return;
  const act = a.getAttribute('data-action');
  if (act === 'st-save' || act === 'st-retry-save') stSave();
  else if (act === 'st-undo') stUndo();
  else if (act === 'st-reload-conflict') stReloadConflict();
  else if (act === 'st-retry-load') { clearPageTimers(); initSettings(state.pageToken); }
  else if (act === 'dismiss-st-success') { state.st.success = null; state.st.warnings = []; renderSettings(); }
}
function handleSettingsInput(e) {
  const t = e.target;
  if (!t || !t.getAttribute) return;
  const path = t.getAttribute('data-st-path');
  if (!path) return;
  stSet(state.st.params, path, t.value);
  state.st.touched[path] = true;
  state.st.serverErrors = [];
  if (state.st.notice && state.st.notice.kind === 'err') state.st.notice = null;
  state.st.clientErrorCount = 0;
  stApplyErrors();
}

/* ================= boot ================= */
function handleViewClick(e) {
  if (state.route === 'overview') handleOverviewClick(e);
  else if (state.route === 'scan') handleScanClick(e);
  else if (state.route === 'bridges') handleBridgeClick(e);
  else if (state.route === 'bemfa') handleBemfaClick(e);
  else if (state.route === 'settings') handleSettingsClick(e);
}
function handleViewInput(e) {
  if (state.route === 'overview') handleOverviewInput(e);
  else if (state.route === 'scan') handleScanInput(e);
  else if (state.route === 'bridges') handleBridgeInput(e);
  else if (state.route === 'settings') handleSettingsInput(e);
}
function handleViewChange(e) {
  if (state.route === 'bridges') handleBridgeChange(e);
  else if (state.route === 'settings') handleSettingsInput(e);
}
function onDocClick(e) {
  if (e.defaultPrevented) return;
  const a = e.target.closest ? e.target.closest('a[href]') : null;
  if (a) {
    const href = a.getAttribute('href') || '';
    if (href.indexOf('#/') === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      tryNavigate(href);
      return;
    }
  }
  const view = document.getElementById('view');
  if (view && view.contains(e.target)) handleViewClick(e);
}
function onDocInput(e) {
  const view = document.getElementById('view');
  if (view && view.contains(e.target)) handleViewInput(e);
}
function onDocChange(e) {
  const view = document.getElementById('view');
  if (view && view.contains(e.target)) handleViewChange(e);
}
function boot() {
  buildNav();
  document.addEventListener('click', onDocClick);
  document.addEventListener('input', onDocInput);
  document.addEventListener('change', onDocChange);
  document.addEventListener('scroll', handleLogScroll, true);
  window.addEventListener('hashchange', onRoute);
  window.addEventListener('beforeunload', e => { if (isDirty()) { e.preventDefault(); e.returnValue = ''; return ''; } });
  onRoute();
}
boot();

</script>
</body>
</html>
"""


class _Handler(BaseHTTPRequestHandler):
    ui = None  # 注入 WebUI 实例

    def log_message(self, fmt, *args):  # 静音访问日志（避免刷屏）
        return

    def _send(self, code: int, ctype: str, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, "application/json; charset=utf-8",
                   json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
        except (TypeError, ValueError) as e:
            raise ValueError("bad length") from e
        if n < 0 or n > MAX_BODY:
            raise ValueError("body too large")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
        elif path == "/api/status":
            self._json(self.ui.status())
        elif path == "/api/scan":
            self._json(self.ui.scanner.snapshot())
        elif path == "/api/config":
            try:
                self._json(self.ui.config_store.get())
            except ConfigStoreError as e:
                self._json(e.payload(), e.status)
            except Exception as e:  # noqa: BLE001
                log.exception("GET /api/config failed: %s", e)
                self._json({"ok": False, "code": "io_error",
                            "msg": "读取 config.yaml 失败。"}, 500)
        else:
            self._send(404, "text/plain; charset=utf-8", b"not found")

    def do_POST(self):
        path = self.path.split("?")[0]
        if path not in ("/api/cmd", "/api/scan", "/api/config"):
            self._send(404, "text/plain; charset=utf-8", b"not found")
            return

        if path == "/api/scan":
            try:
                snap, started = self.ui.scanner.start()
                self._json(snap, 202 if started else 200)
            except Exception as e:  # noqa: BLE001
                log.exception("POST /api/scan failed: %s", e)
                self._json({"ok": False, "code": "io_error", "msg": "扫描启动失败。"}, 500)
            return

        try:
            data = self._read_json()
        except Exception:  # noqa: BLE001
            if path == "/api/cmd":
                self._json({"ok": False, "msg": "bad json"}, 400)
            else:
                self._json({"ok": False, "code": "validation",
                            "msg": "bad json",
                            "errors": [{"field": "body", "msg": "请求体不是合法 JSON。"}]}, 400)
            return

        if not isinstance(data, dict):
            if path == "/api/cmd":
                self._json({"ok": False, "msg": "bad json"}, 400)
            else:
                self._json({"ok": False, "code": "validation",
                            "errors": [{"field": "body", "msg": "请求体必须是 JSON 对象。"}]}, 400)
            return

        if path == "/api/cmd":
            aid = str(data.get("aid", ""))
            dp = str(data.get("dp", "1"))
            val = data.get("value")
            if isinstance(val, bool):
                val = "true" if val else "false"
            val = str(val)
            ok = self.ui.core.execute(aid, dp, val)
            self._json({"ok": ok, "aid": aid, "dp": dp, "value": val})
            return

        # /api/config
        try:
            res = self.ui.config_store.save(
                data.get("section"), data.get("rev"), data.get("data"))
            self._json(res, 200)
        except ConfigStoreError as e:
            self._json(e.payload(), e.status)
        except Exception as e:  # noqa: BLE001
            log.exception("POST /api/config failed: %s", e)
            self._json({"ok": False, "code": "io_error",
                        "msg": "保存 config.yaml 失败。"}, 500)


class WebUI:
    def __init__(self, cfg: dict, core, gw, tuya, ha, bemfa, config_dir: str | None = None):
        self.cfg = cfg
        self.core = core
        self.gw = gw
        self.tuya = tuya
        self.ha = ha
        self.bemfa = bemfa
        self.started = time.time()
        self.port = int(cfg.get("web", {}).get("port", 8080))
        self.config_dir = config_dir or os.environ.get("CONFIG_DIR", "/config")
        self.config_store = ConfigStore(self.config_dir, cfg)
        self.scanner = ScanManager(gw, tuya, core)
        self._srv = None

    def start(self):
        handler = type("Handler", (_Handler,), {"ui": self})
        try:
            self._srv = ThreadingHTTPServer(("0.0.0.0", self.port), handler)
        except OSError as e:
            log.error("Web 控制台启动失败（端口 %d）: %s", self.port, e)
            return
        t = threading.Thread(target=self._srv.serve_forever, name="webui", daemon=True)
        t.start()
        log.info("Web 控制台已启动: http://<本机IP>:%d/", self.port)

    def status(self) -> dict:
        now = time.time()
        devs = []
        for d in self.core.devices.values():
            devs.append({
                "aid": d["aid"], "name": d["name"], "type": d["type"],
                "transport": d["transport"],
                "state": self.core.state.get(d["aid"], {}),
                "state_dp": d.get("state_dp", "1"),
                "temp_dp": d.get("temp_dp"),
                "temp_min": d.get("temp_min"), "temp_max": d.get("temp_max"),
                "module": d.get("module") or "", "cid": d.get("cid") or "",
            })
        last_raw = getattr(self.bemfa, "_last_raw", {}) if self.bemfa else {}
        topics = [{
            "topic": t.get("topic"), "device": t.get("device"),
            "kind": t.get("kind"), "dp": t.get("dp"),
            "last": last_raw.get(t.get("topic")),
        } for t in self.cfg["bemfa"].get("topics", [])]

        uid = (self.cfg["bemfa"].get("uid") or "")
        uid_mask = (uid[:4] + "…" + uid[-4:]) if len(uid) > 10 else ("已配" if uid else "—")

        gw = self.gw
        gateway_link = {
            "ok": bool(gw and gw.logged_in),
            "host": self.cfg["gateway"].get("host"),
            "last_ok_ts": getattr(gw, "last_login_ts", 0) if gw else 0,
            "last_control": getattr(gw, "last_control", None) if gw else None,
        }
        ha = self.ha
        mqtt_link = {
            "ok": bool(ha and ha.connected.is_set()),
            "host": self.cfg["mqtt"].get("host"), "port": self.cfg["mqtt"].get("port"),
            "discovery_ts": getattr(ha, "discovery_ts", 0) if ha else 0,
            "discovery_count": getattr(ha, "discovery_count", 0) if ha else 0,
        }
        bemfa = self.bemfa
        bemfa_link = {
            "enabled": bool(bemfa and bemfa.enabled),
            "ok": bool(bemfa and bemfa.enabled and bemfa.connected.is_set()),
            "topic_count": len(topics), "uid_mask": uid_mask,
        }
        knx_poll = dict(getattr(self.core, "last_knx_poll", {"ts": 0, "ok": None, "module": None}))
        tuya_poll = dict(getattr(self.core, "last_tuya_poll", {"ts": 0, "ok": None}))
        tuya_link = {
            "ok": bool(tuya_poll.get("ok")),
            "devices": sum(1 for d in self.core.devices.values() if d["transport"] == "tuya"),
            "last_ts": tuya_poll.get("ts", 0),
        }
        return {
            "now": now,
            "uptime_s": now - self.started,
            "links": {"gateway": gateway_link, "mqtt": mqtt_link, "bemfa": bemfa_link,
                      "tuya": tuya_link, "knx_poll": {
                          "ok": knx_poll.get("ok"), "ts": knx_poll.get("ts", 0),
                          "module": knx_poll.get("module")}},
            "devices": devs,
            "topics": topics,
            "logs": zlog.tail(150),
        }
