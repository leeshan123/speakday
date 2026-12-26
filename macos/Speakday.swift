import AppKit
import WebKit

// Sign in through the user's browser. Never follow the OAuth redirect in an embedded web view.
private final class NoRedirect: NSObject, URLSessionTaskDelegate {
  func urlSession(
    _ session: URLSession, task: URLSessionTask,
    willPerformHTTPRedirection response: HTTPURLResponse,
    newRequest request: URLRequest,
    completionHandler: @escaping (URLRequest?) -> Void
  ) {
    completionHandler(nil)
  }
}

@MainActor
final class Speakday: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate,
  WKUIDelegate, WKDownloadDelegate
{
  private var window: NSWindow!
  private var web: WKWebView!
  private let child = Process()
  private let parentPipe = Pipe()
  private let readyPipe = Pipe()
  private let messages = Pipe()
  private var base: URL?
  private var quitting = false
  private var stopping = false
  private var alertShown = false
  private var signingIn = false
  private var progress = NSProgressIndicator()
  private var root: URL!
  private var logFile: URL!
  private var downloads = Set<WKDownload>()

  func applicationDidFinishLaunching(_ notification: Notification) {
    buildMenu()
    makeWindow()
    guard let marker = Bundle.main.url(forResource: "ProjectRoot", withExtension: nil),
      let folder = try? String(contentsOf: marker, encoding: .utf8), folder.hasPrefix("/")
    else {
      fail("프로젝트 위치를 확인할 수 없어요. 앱을 다시 빌드해 주세요.")
      return
    }
    root = URL(fileURLWithPath: folder, isDirectory: true)
    let logDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
      "Library/Logs/Speakday")
    try? FileManager.default.createDirectory(
      at: logDir, withIntermediateDirectories: true,
      attributes: [.posixPermissions: 0o700])
    logFile = logDir.appendingPathComponent("app.log")
    start()
  }

  private func record(_ event: String) {
    // This log is limited to lifecycle events. Never log request URLs, answers or server output.
    guard let file = logFile else { return }
    let line = "\(ISO8601DateFormatter().string(from: Date()))  \(event)\n"
    let old = ((try? String(contentsOf: file, encoding: .utf8)) ?? "").suffix(24000)
    try? (String(old) + line).write(to: file, atomically: true, encoding: .utf8)
    try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
  }

  private func buildMenu() {
    let bar = NSMenu()
    func section(_ title: String) -> NSMenu {
      let menu = NSMenu(title: title)
      let item = NSMenuItem()
      bar.addItem(item)
      item.submenu = menu
      return menu
    }
    let app = section("Speakday")
    app.addItem(
      withTitle: "Speakday 정보", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)),
      keyEquivalent: "")
    app.addItem(withTitle: "실행 기록 열기", action: #selector(showLog), keyEquivalent: "").target = self
    app.addItem(.separator())
    app.addItem(
      withTitle: "Speakday 가리기", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
    app.addItem(
      withTitle: "Speakday 종료", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    let edit = section("편집")
    for (name, command, key) in [
      ("실행 취소", "undo:", "z"), ("다시 실행", "redo:", "Z"),
      ("오려두기", "cut:", "x"), ("복사", "copy:", "c"),
      ("붙여넣기", "paste:", "v"), ("전체 선택", "selectAll:", "a"),
    ] {
      edit.addItem(withTitle: name, action: Selector(command), keyEquivalent: key)
    }
    let view = section("보기")
    view.addItem(withTitle: "새로고침", action: #selector(refresh), keyEquivalent: "r").target = self
    view.addItem(
      withTitle: "최소화", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
    view.addItem(
      withTitle: "창 닫기", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
    NSApp.mainMenu = bar
  }

  @objc private func showLog() {
    if let file = logFile { NSWorkspace.shared.activateFileViewerSelecting([file]) }
  }
  @objc private func refresh() {
    if web.microphoneCaptureState == .none { web.reload() }
  }

  private func makeWindow() {
    let bounds = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1200, height: 830)
    let area = NSRect(
      x: 0, y: 0, width: min(bounds.width - 48, 1320), height: min(bounds.height - 62, 920))
    window = NSWindow(
      contentRect: area, styleMask: [.titled, .closable, .resizable, .miniaturizable],
      backing: .buffered, defer: false)
    window.delegate = self
    window.title = "Speakday"
    window.minSize = NSSize(width: 640, height: 510)
    window.isReleasedWhenClosed = false
    window.center()
    window.setFrameAutosaveName("SpeakdayMainWindow")
    let options = WKWebViewConfiguration()
    options.mediaTypesRequiringUserActionForPlayback = []
    #if SPEAKDAY_QA
      options.websiteDataStore = .nonPersistent()
    #endif
    web = WKWebView(frame: area, configuration: options)
    web.navigationDelegate = self
    web.uiDelegate = self
    web.allowsBackForwardNavigationGestures = true
    window.contentView = web
    progress.style = .spinning
    progress.translatesAutoresizingMaskIntoConstraints = false
    web.addSubview(progress)
    NSLayoutConstraint.activate([
      progress.centerXAnchor.constraint(equalTo: web.centerXAnchor),
      progress.centerYAnchor.constraint(equalTo: web.centerYAnchor),
    ])
    progress.startAnimation(nil)
    #if SPEAKDAY_QA
      window.orderBack(nil)
    #else
      window.makeKeyAndOrderFront(nil)
      NSApp.activate(ignoringOtherApps: true)
    #endif
  }

  private func start() {
    let files = FileManager.default
    let python = root.appendingPathComponent(".venv/bin/python")
    guard files.isExecutableFile(atPath: python.path),
      files.isReadableFile(atPath: root.appendingPathComponent("dist/index.html").path),
      files.isReadableFile(atPath: root.appendingPathComponent("server/desktop.py").path)
    else {
      fail("프로젝트 폴더와 실행 파일을 확인해 주세요. 폴더를 옮겼다면 새 위치에서 앱을 다시 빌드해 주세요.")
      return
    }
    let home = files.homeDirectoryForCurrentUser.path
    var env = ProcessInfo.processInfo.environment.filter {
      ["HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"].contains(
        $0.key)
    }
    env["PATH"] =
      "\(home)/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    #if SPEAKDAY_QA
      let isolated = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent(
        "qa-home")
      guard ProcessInfo.processInfo.environment["TOEIC_HOME"] == isolated.path,
        !files.fileExists(atPath: root.appendingPathComponent("data/items.json").path),
        !files.fileExists(atPath: root.appendingPathComponent(".local").path)
      else {
        fail("예제 전용 임시 폴더에서만 검증할 수 있어요.")
        return
      }
      env["TOEIC_HOME"] = isolated.path
    #endif
    child.environment = env
    child.executableURL = python
    child.currentDirectoryURL = root
    child.arguments = ["-m", "server.desktop"]
    child.standardInput = parentPipe
    child.standardOutput = readyPipe
    child.standardError = messages
    child.terminationHandler = { [weak self] _ in
      DispatchQueue.main.async { [weak self] in self?.serverExited() }
    }
    do { try child.run() } catch {
      fail("로컬 서버를 실행하지 못했어요. 프로젝트 폴더 접근 권한을 확인해 주세요.")
      return
    }
    record("서버 시작")
    let reader = readyPipe.fileHandleForReading
    DispatchQueue.global(qos: .userInitiated).async { [weak self] in
      var response = Data()
      while response.count < 20 {
        let byte = reader.readData(ofLength: 1)
        if byte.isEmpty || byte.first == 10 { break }
        response.append(byte)
      }
      let line = String(decoding: response, as: UTF8.self)
      DispatchQueue.main.async { [weak self] in self?.ready(line) }
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 35) { [weak self] in
      guard let self, self.base == nil, !self.quitting else { return }
      self.fail("서버를 준비하는 데 시간이 오래 걸려요. 폴더 접근 권한을 확인하고 다시 열어 주세요.")
    }
  }

  private func ready(_ line: String) {
    guard !quitting, child.isRunning, line.hasPrefix("READY "),
      let port = Int(line.dropFirst(6)), (8765...8774).contains(port),
      let origin = URL(string: "http://127.0.0.1:\(port)")
    else { return }
    base = origin
    record("앱 서버 준비 완료")
    web.load(URLRequest(url: origin.appendingPathComponent("/")))
  }

  private func serverExited() {
    if quitting {
      record("로컬 서버 종료")
      if stopping { NSApp.reply(toApplicationShouldTerminate: true) }
      return
    }
    let data = messages.fileHandleForReading.readDataToEndOfFile()
    let detail = String(decoding: data, as: UTF8.self)
    if detail.contains("already running") {
      fail("Speakday가 이미 실행 중이에요. 기존 창을 사용해 주세요.")
    } else {
      fail("로컬 서버가 중단됐어요. 프로젝트와 포트 사용 상태를 확인하고 앱을 다시 열어 주세요.")
    }
  }

  private func confirmClose() -> Bool {
    if web.microphoneCaptureState == .none && downloads.isEmpty { return true }
    let msg = NSAlert()
    msg.messageText = "진행 중인 녹음이나 다운로드를 중지할까요?"
    msg.addButton(withTitle: "계속 학습")
    msg.addButton(withTitle: "종료")
    return msg.runModal() == .alertSecondButtonReturn
  }

  func windowShouldClose(_ sender: NSWindow) -> Bool {
    NSApp.terminate(nil)
    return false
  }
  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    if quitting { return stopping ? .terminateLater : .terminateNow }
    if !alertShown && !confirmClose() { return .terminateCancel }
    quitting = true
    web.stopLoading()
    window.orderOut(nil)
    guard child.isRunning else { return .terminateNow }
    stopping = true
    try? parentPipe.fileHandleForWriting.close()
    // EOF normally shuts down Uvicorn within a tick. Only signal our own subprocess.
    DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak self] in
      guard let self, self.child.isRunning else { return }
      self.child.terminate()
    }
    return .terminateLater
  }
  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool
  {
    if !quitting { window.makeKeyAndOrderFront(nil) }
    return true
  }

  private func fail(_ text: String) {
    guard !quitting && !alertShown else { return }
    alertShown = true
    record(text)
    #if SPEAKDAY_QA
      print("QA FAIL", text)
    #else
      let error = NSAlert()
      error.messageText = "Speakday를 열 수 없어요"
      error.informativeText = text
      error.addButton(withTitle: "종료")
      error.runModal()
    #endif
    NSApp.terminate(nil)
  }

  private func local(_ url: URL?) -> Bool {
    guard let url, let base else { return false }
    return url.scheme == "http" && url.host == "127.0.0.1" && url.port == base.port
      && url.user == nil && url.password == nil
  }

  private func openSignIn() {
    guard !signingIn, let base else { return }
    signingIn = true
    var req = URLRequest(url: base.appendingPathComponent("api/plan/connect"))
    req.httpMethod = "POST"
    req.setValue(base.absoluteString, forHTTPHeaderField: "Origin")
    req.timeoutInterval = 25
    let session = URLSession(configuration: .ephemeral, delegate: NoRedirect(), delegateQueue: nil)
    session.dataTask(with: req) { [weak self] _, reply, _ in
      let http = reply as? HTTPURLResponse
      let dest = http?.value(forHTTPHeaderField: "Location").flatMap(URL.init(string:))
      DispatchQueue.main.async { [weak self] in
        guard let self, !self.quitting else { return }
        self.signingIn = false
        if http?.statusCode == 303, let url = dest, url.scheme == "https",
          url.host == "auth.openai.com", url.path == "/api/accounts/authorize",
          NSWorkspace.shared.open(url)
        {
          return
        }
        self.notice("로그인 창을 열 수 없어요. 인터넷 연결을 확인하고 다시 시도해 주세요.")
      }
    }.resume()
    session.finishTasksAndInvalidate()
  }
  private func notice(_ text: String) {
    record(text)
    let alert = NSAlert()
    alert.messageText = text
    alert.beginSheetModal(for: window)
  }

  func webView(
    _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    guard let url = action.request.url else {
      decisionHandler(.cancel)
      return
    }
    let fromApp = action.sourceFrame.isMainFrame && local(action.sourceFrame.request.url)
    if action.targetFrame?.isMainFrame == false {
      // Permit the embedded video player without loading arbitrary sites as the main app.
      if url.scheme == "about"
        || (url.scheme == "https"
          && ["www.youtube.com", "www.youtube-nocookie.com"].contains(url.host ?? ""))
      {
        decisionHandler(.allow)
      } else {
        decisionHandler(.cancel)
      }
      return
    }
    if action.targetFrame == nil || !local(url) {
      decisionHandler(.cancel)
      if fromApp && local(url) && url.path == "/api/plan/connect"
        && action.request.httpMethod == "POST"
      {
        openSignIn()
      } else if fromApp && action.request.httpMethod == "GET"
        && (url.scheme == "https"
          || (local(url)
            && (url.path.hasPrefix("/api/books/") || url.path.hasPrefix("/api/source/"))))
      {
        NSWorkspace.shared.open(url)
      }
      return
    }
    if url.path == "/api/paper" && action.request.httpMethod == "GET" {
      decisionHandler(.download)
    } else {
      decisionHandler(.allow)
    }
  }

  func webView(
    _ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
    initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
    decisionHandler: @escaping (WKPermissionDecision) -> Void
  ) {
    let ownPage =
      frame.isMainFrame && local(webView.url) && origin.protocol == "http"
      && origin.host == "127.0.0.1" && origin.port == base?.port
    decisionHandler(ownPage && type == .microphone ? .prompt : .deny)
  }

  func webView(
    _ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
    initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void
  ) {
    guard frame.isMainFrame && local(frame.request.url) else {
      completionHandler(nil)
      return
    }
    let panel = NSOpenPanel()
    panel.canChooseDirectories = false
    panel.allowsMultipleSelection = parameters.allowsMultipleSelection
    panel.allowedContentTypes = [.pdf]
    panel.beginSheetModal(for: window) { result in
      completionHandler(result == .OK ? panel.urls : nil)
    }
  }

  func webView(
    _ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload
  ) {
    downloads.insert(download)
    download.delegate = self
  }
  func download(
    _ download: WKDownload, decideDestinationUsing response: URLResponse,
    suggestedFilename: String, completionHandler: @escaping (URL?) -> Void
  ) {
    guard local(response.url), response.mimeType == "application/pdf" else {
      downloads.remove(download)
      completionHandler(nil)
      notice("PDF를 만들 수 없어요. 복습할 문제와 날짜를 확인해 주세요.")
      return
    }
    // WebKit requires an unused destination. Never overwrite a handwritten copy.
    #if SPEAKDAY_QA
      let folder = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent(
        "qa-home")
    #else
      let folder = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
    #endif
    let proposed = URL(fileURLWithPath: suggestedFilename).deletingPathExtension().lastPathComponent
    let stem = proposed.hasPrefix("speakday-") ? proposed : "Speakday"
    var destination = folder.appendingPathComponent(stem + ".pdf")
    var count = 1
    while FileManager.default.fileExists(atPath: destination.path) {
      count += 1
      destination = folder.appendingPathComponent("\(stem) (\(count)).pdf")
    }
    completionHandler(destination)
  }
  func downloadDidFinish(_ download: WKDownload) {
    downloads.remove(download)
    #if SPEAKDAY_QA
      print("QA OK: PDF download")
      NSApp.terminate(nil)
    #else
      record("PDF 다운로드 완료")
      window.title = "Speakday · 다운로드 폴더에 PDF를 저장했어요"
      DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in
        self?.window.title = "Speakday"
      }
    #endif
  }
  func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
    if downloads.remove(download) != nil && !quitting {
      notice("다운로드 폴더에 저장할 수 없어요. 저장 공간과 폴더 접근 권한을 확인해 주세요.")
    }
  }
  func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
    guard local(webView.url) else { return }
    progress.stopAnimation(nil)
    progress.removeFromSuperview()
    record("학습 화면 로드 완료")
    #if SPEAKDAY_QA
      checkScreen(0)
    #endif
  }
  func webView(
    _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
    withError error: Error
  ) {
    let code = (error as NSError).code
    if code != NSURLErrorCancelled && code != 102 && !quitting && webView.url == nil {
      fail("학습 화면을 열지 못했어요. 앱을 다시 실행해 주세요.")
    }
  }
  func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
    if !quitting && child.isRunning { webView.reload() }
  }
  #if SPEAKDAY_QA
    private func checkDownload() {
      let script = """
        const d = await (await fetch("/api/dashboard")).json()
        if (!d.demo) throw new Error("demo only")
        if (!d.today_sets) return false
        const link=document.createElement("a")
        link.download=""
        link.href="/api/paper?scope=all&day="+d.date+"&solutions=true"
        document.body.appendChild(link)
        link.click()
        return true
        """
      web.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { result in
        switch result {
        case .failure: self.fail("QA 화면 조회 실패")
        case .success(let active): if active as? Bool != true { NSApp.terminate(nil) }
        }
      }
      DispatchQueue.main.asyncAfter(deadline: .now() + 15) { self.fail("QA 다운로드 시간 초과") }
    }
    private func checkScreen(_ attempt: Int) {
      let script = """
            Boolean(document.querySelector("h1")?.textContent?.includes("오늘의 학습") &&
            document.body.innerText.includes("문장별 숙련도") &&
            window.isSecureContext && navigator.mediaDevices?.getUserMedia &&
            window.AudioWorkletNode && window.speechSynthesis)
        """
      web.evaluateJavaScript(script) { [weak self] value, _ in
        guard let self else { return }
        if (value as? Bool) == true {
          print(
            "QA OK: dashboard, mastery, secure context, microphone API, AudioWorklet, speech synthesis"
          )
          self.checkDownload()
        } else if attempt < 40 {
          DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { self.checkScreen(attempt + 1) }
        } else {
          self.fail("기본 화면과 WebKit 기능 확인 실패")
        }
      }
    }
  #endif
}

MainActor.assumeIsolated {
  let application = NSApplication.shared
  let delegate = Speakday()
  application.delegate = delegate
  application.setActivationPolicy(.regular)
  withExtendedLifetime(delegate) { application.run() }
}
