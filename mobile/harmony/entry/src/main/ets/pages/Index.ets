import { webview } from '@kit.ArkWeb';
import { common } from '@kit.AbilityKit';
import { fileIo, picker } from '@kit.CoreFileKit';
import { util } from '@kit.ArkTS';

const HOME: string = 'https://example.invalid/xvideo/harmony/';

@Entry
@Component
struct Index {
  private controller: webview.WebviewController = new webview.WebviewController();
  private codec: util.Base64Helper = new util.Base64Helper();
  @State message: string = '请在上方下载视频';
  @State saving: boolean = false;

  private async connect(): Promise<void> {
    if (this.controller.getUrl() !== HOME) return;
    try {
      const ctx = this.getUIContext().getHostContext() as common.UIAbilityContext;
      const bytes = await ctx.resourceManager.getRawFileContent('export.js');
      const script = util.TextDecoder.create('utf-8').decodeToString(bytes);
      await this.controller.runJavaScript(script);
    } catch {
      this.message = '连接失败，请重新加载';
    }
  }

  // 仅读取固定页面上的待存文件。网页不能指定系统路径或调用设备接口。
  private async value(expression: string): Promise<string> {
    if (this.controller.getUrl() !== HOME) throw new Error('Unexpected origin');
    const raw = await this.controller.runJavaScript(expression);
    if (raw.startsWith('"')) return JSON.parse(raw) as string;
    return raw;
  }

  private async piece(offset: number): Promise<Uint8Array> {
    for (let spin = 0; spin < 400; spin++) {
      const data = await this.value('window.xvArk.read(' + offset.toString() + ')');
      if (data === '!') throw new Error('Cancelled');
      if (data.length > 0) return this.codec.decodeSync(data);
      await new Promise<void>((resolve) => { setTimeout(resolve, 12); });
    }
    throw new Error('Read timed out');
  }

  private async save(): Promise<void> {
    if (this.saving) return;
    this.saving = true;
    let writing = false;
    try {
      const meta = await this.value('window.xvArk ? window.xvArk.info() : ""');
      if (!meta) {
        this.message = '请先等待视频下载完成';
        return;
      }
      const parts = meta.split('|');
      const bytes = Number(parts[1]);
      if (!/^[A-Za-z0-9_-]{1,110}\.(mp4|zip)$/.test(parts[0]) ||
          !Number.isSafeInteger(bytes) || bytes < 1) throw new Error('Invalid metadata');
      const opts = new picker.DocumentSaveOptions();
      opts.newFileNames = [parts[0]];
      const ctx = this.getUIContext().getHostContext() as common.UIAbilityContext;
      const result = await new picker.DocumentViewPicker(ctx).save(opts);
      if (result.length === 0) {
        this.message = '可再次点击保存';
        return;
      }
      writing = true;
      const file = await fileIo.open(result[0], fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.TRUNC);
      try {
        let written = 0;
        while (written < bytes) {
          const chunk = await this.piece(written);
          if (chunk.byteLength < 1 || written + chunk.byteLength > bytes) throw new Error('Invalid length');
          const count = await fileIo.write(file.fd, chunk.buffer);
          if (count !== chunk.byteLength) throw new Error('Short write');
          written += count;
          this.message = '正在保存 ' + Math.floor(written * 100 / bytes).toString() + '%';
        }
      } finally {
        await fileIo.close(file);
      }
      await this.value('window.xvArk.finish(true); "ok"');
      this.message = '已保存到所选位置';
    } catch {
      if (writing) {
        try { await this.value('window.xvArk.finish(false); "ok"'); } catch {}
        this.message = '保存失败，请检查空间并重试';
      } else {
        this.message = '尚未保存，请重试';
      }
    } finally {
      this.saving = false;
    }
  }

  build() {
    Column() {
      Web({ src: HOME, controller: this.controller })
        .javaScriptAccess(true)
        .domStorageAccess(true)
        .fileAccess(false)
        .onLoadIntercept((event) => {
          if (!event || !event.data.isMainFrame()) return false;
          return event.data.getRequestUrl() !== HOME;
        })
        .onPageEnd(() => { this.connect(); })
        .layoutWeight(1)
        .width('100%')
      Row({ space: 8 }) {
        Text(this.message).layoutWeight(1).fontSize(13).fontColor('#41516b')
        Button('保存到文件').fontSize(15).enabled(!this.saving).onClick(() => { this.save(); })
      }.width('100%').padding(14).backgroundColor('#F1F4F8')
    }.height('100%').width('100%')
  }
}
