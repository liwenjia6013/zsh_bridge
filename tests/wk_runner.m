// 测试专用：在 WKWebView 里加载一个 URL，等页面稳定后执行一段 async JS，打印 RESULT:<字符串>。
// 用法：WK_WIDTH=1440 WK_HEIGHT=1000 wk_runner <url> <script.js>
// 仅依赖 macOS 自带 Cocoa / WebKit，不引入项目依赖。
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

@interface Runner : NSObject <WKNavigationDelegate>
@property (strong) WKWebView *wv;
@property (strong) NSWindow *win;
@property (copy) NSString *script;
@end

@implementation Runner
- (instancetype)initWithURL:(NSString *)urlStr script:(NSString *)script width:(CGFloat)ww height:(CGFloat)hh {
  self = [super init];
  if (!self) return nil;
  WKWebViewConfiguration *cfg = [[WKWebViewConfiguration alloc] init];
  cfg.websiteDataStore = [WKWebsiteDataStore nonPersistentDataStore];
  WKUserContentController *ucc = [[WKUserContentController alloc] init];
  NSString *inject = @"window.__errs=[];"
    "window.addEventListener('error',function(e){window.__errs.push('error: '+(e.message||e.error));});"
    "window.addEventListener('unhandledrejection',function(e){window.__errs.push('rejection: '+(e.reason&&(e.reason.stack||e.reason.message||e.reason)));});"
    "window.__fetchLog=[];window.__postBodies=[];"
    "(function(){var of=window.fetch.bind(window);window.fetch=function(input,init){try{"
    "var u=(typeof input==='string')?input:(input&&input.url)||'';"
    "var m=((init&&init.method)||'GET').toUpperCase();"
    "window.__fetchLog.push({m:m,u:String(u),t:Date.now()});"
    "if(m==='POST'&&String(u).indexOf('/api/config')>=0&&init&&init.body){try{window.__postBodies.push(JSON.parse(init.body));}catch(e){}}"
    "}catch(e){}return of(input,init);};})();";
  [ucc addUserScript:[[WKUserScript alloc] initWithSource:inject injectionTime:WKUserScriptInjectionTimeAtDocumentStart forMainFrameOnly:YES]];
  cfg.userContentController = ucc;
  self.wv = [[WKWebView alloc] initWithFrame:NSMakeRect(0,0,ww,hh) configuration:cfg];
  self.win = [[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,ww,hh) styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
  [self.win setContentSize:NSMakeSize(ww,hh)];
  [self.wv setFrame:NSMakeRect(0,0,ww,hh)];
  self.win.contentView = self.wv;
  self.win.releasedWhenClosed = NO;
  self.wv.navigationDelegate = self;
  self.script = script;
  [self.wv loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:urlStr]]];
  return self;
}
- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
  dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(1.2 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
    [webView callAsyncJavaScript:self.script arguments:@{} inFrame:nil inContentWorld:WKContentWorld.pageWorld completionHandler:^(id result, NSError *error) {
      if (error) {
        printf("JSERR:%s\n", [[error localizedDescription] UTF8String]);
      } else {
        NSString *s = [result isKindOfClass:[NSString class]] ? result : [NSString stringWithFormat:@"%@", result];
        printf("RESULT:%s\n", [s UTF8String]);
      }
      fflush(stdout);
      dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.2 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{ exit(error ? 1 : 0); });
    }];
  });
}
- (void)webView:(WKWebView *)webView didFailNavigation:(WKNavigation *)navigation withError:(NSError *)error {
  printf("NAVFAIL:%s\n", [[error localizedDescription] UTF8String]); fflush(stdout); exit(1);
}
- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
  printf("NAVFAIL:%s\n", [[error localizedDescription] UTF8String]); fflush(stdout); exit(1);
}
@end

int main(int argc, const char *argv[]) {
  @autoreleasepool {
    if (argc < 3) { printf("usage: wk_runner <url> <script.js>\n"); return 64; }
    NSString *urlStr = [NSString stringWithUTF8String:argv[1]];
    NSString *scriptPath = [NSString stringWithUTF8String:argv[2]];
    NSString *script = [NSString stringWithContentsOfFile:scriptPath encoding:NSUTF8StringEncoding error:nil];
    NSString *wenv = [[NSProcessInfo processInfo] environment][@"WK_WIDTH"];
    NSString *henv = [[NSProcessInfo processInfo] environment][@"WK_HEIGHT"];
    NSString *tenv = [[NSProcessInfo processInfo] environment][@"WK_TIMEOUT"];
    CGFloat ww = wenv ? [wenv doubleValue] : 1440.0;
    CGFloat hh = henv ? [henv doubleValue] : 1200.0;
    NSTimeInterval timeout = tenv ? [tenv doubleValue] : 45.0;
    NSApplication *app = [NSApplication sharedApplication];
    [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
    Runner *runner = [[Runner alloc] initWithURL:urlStr script:script width:ww height:hh];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(timeout * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{ printf("TIMEOUT\n"); fflush(stdout); exit(2); });
    [app run];
  }
  return 0;
}
