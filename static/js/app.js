/* AnyFile 前端：Vue 3（全局构建，无需打包步骤） */

const { createApp } = Vue;

const collator = new Intl.Collator("zh-Hans-CN", { numeric: true, sensitivity: "base" });
const RENDER_BATCH = 120;

const lazyImageObserver =
  typeof IntersectionObserver !== "undefined"
    ? new IntersectionObserver(
        (entries, observer) => {
          for (const entry of entries) {
            if (!entry.isIntersecting) continue;
            const image = entry.target;
            const src = image.dataset.lazySrc;
            if (src) {
              image.src = src;
              image.dataset.lazyLoaded = "1";
            }
            observer.unobserve(image);
          }
        },
        { rootMargin: "600px 0px" }
      )
    : null;

function applyLazySrc(image, value) {
  const next = String(value || "");
  if (image.dataset.lazySrc === next) return;
  image.dataset.lazySrc = next;
  image.dataset.lazyLoaded = "0";
  if (!next) {
    image.removeAttribute("src");
    if (lazyImageObserver) lazyImageObserver.unobserve(image);
    return;
  }
  if (!lazyImageObserver) {
    image.src = next;
    image.dataset.lazyLoaded = "1";
    return;
  }
  lazyImageObserver.observe(image);
}

const lazySrcDirective = {
  mounted(el, binding) {
    applyLazySrc(el, binding.value);
  },
  updated(el, binding) {
    applyLazySrc(el, binding.value);
  },
  unmounted(el) {
    if (lazyImageObserver) lazyImageObserver.unobserve(el);
  },
};

const TABS = [
  { key: "all", label: "全部" },
  { key: "video", label: "视频" },
  { key: "image", label: "图片" },
  { key: "audio", label: "音频" },
  { key: "document", label: "文档" },
  { key: "other", label: "其他" },
];

const KIND_COLORS = {
  video: "#b8a9dd",
  image: "#f5a8cf",
  audio: "#7fe0cf",
  document: "#ffc98a",
  archive: "#8fb8ff",
  code: "#9fe6a8",
  other: "#a79bbd",
};

/* 浅色主题不能复用深色主题的浅色点缀，必须保证文字至少 4.5:1。 */
const KIND_COLORS_LIGHT = {
  video: "#5f4a8c",
  image: "#9c3f6e",
  audio: "#0f6a5c",
  document: "#8a5500",
  archive: "#2f5fa8",
  code: "#2f6b3a",
  other: "#5b536e",
};

/* ---------------------------------------------------------------- 工具函数 */

function kindBucket(kind) {
  return ["video", "image", "audio", "document", "archive", "code", "other"].includes(kind)
    ? kind
    : "other";
}

function fmtSize(bytes) {
  const size = Number(bytes) || 0;
  if (size <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = size;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  const digits = value >= 100 || index === 0 ? 0 : 1;
  return `${value.toFixed(digits)} ${units[index]}`;
}

function fmtDuration(seconds) {
  const total = Math.round(Number(seconds) || 0);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const mm = hours > 0 ? String(minutes).padStart(2, "0") : String(minutes);
  return `${hours > 0 ? `${hours}:` : ""}${mm}:${String(secs).padStart(2, "0")}`;
}

function timeOnly(value) {
  if (!value) return "";
  const parts = String(value).split(" ");
  return parts.length > 1 ? parts[1] : value;
}

/* -------------------------------------------------------------------- 应用 */

const app = createApp({
  data() {
    return {
      items: [],
      categoryTree: [],
      customCategories: [],
      tags: [],
      quickViews: [],
      basicLabels: {},
      basicCategories: [],
      tagFilters: [],
      spaces: [],
      activeSpaceId: "default",
      activeSpaceName: "默认空间",
      roots: [],
      settingsOpen: false,
      settingsRequest: null,
      settingsBusy: false,
      settingsError: "",
      newRoot: "",
      library: { root: "", exists: true, count: 0, total_size: 0, scanned_at: "" },
      loading: true,
      loadingStartedAt: 0,
      loadingElapsed: 0,
      scanFound: 0,
      scanDirs: 0,
      scanTotal: 0,
      scanPercent: null,
      scanPhase: "",
      error: "",
      query: "",
      queryInput: "",
      sort: "name",
      sortOpen: false,
      sortMenuStyle: { top: "0px", right: "0px" },
      groupBy: "none",
      groupOpen: false,
      groupMenuStyle: { top: "0px", right: "0px" },
      toolbarOverflow: false,
      toolbarCanLeft: false,
      toolbarCanRight: false,
      groupOptions: [
        { value: "none", label: "不分组" },
        { value: "name", label: "名称 A-Z" },
        { value: "time", label: "修改时间" },
        { value: "root", label: "按目录" },
      ],
      moreOpen: false,
      tourOpen: false,
      tourReady: false,
      tourIndex: 0,
      tourStep: null,
      tourSpotStyle: { display: "none" },
      tourCardStyle: { left: "0px", top: "0px" },
      doubleClickDefault: false,
      rememberPlayback: true,
      rememberView: true,
      ignoreClassified: false,
      savedPage: 1,
      savedScrollY: 0,
      sortOptions: [
        { value: "name", label: "名称" },
        { value: "mtime", label: "修改时间" },
        { value: "size", label: "文件大小" },
        { value: "duration", label: "时长" },
      ],
      mode: "all",
      theme: "dark",
      viewMode: "grid",
      density: 320,
      page: 1,
      pageSize: 50,
      pageSizeOptions: [50, 100, 200, 500, "all"],
      pageMenuOpen: false,
      muted: false,
      uiReady: false,
      uiTimer: null,
      contentRevision: 0,
      renderLimit: RENDER_BATCH,
      categoryRevision: "",
      tagRevision: "",
      _revisionTimer: null,
      _syncingRemote: false,
      _uiCommandTimer: null,
      _uiCommandBusy: false,
      savedSelectedId: "",
      selectionAnchorId: "",
      selectedIds: [],
      selected: null,
      current: null,
      playRequest: null,
      playbackError: false,
      imageError: false,
      imageLoading: false,
      imageScale: 1,
      imageX: 0,
      imageY: 0,
      imageDragging: false,
      imagePanStartX: 0,
      imagePanStartY: 0,
      imageOriginX: 0,
      imageOriginY: 0,
      textContent: "",
      textLoading: false,
      textError: "",
      textTruncated: false,
      textFormat: "",
      textMeta: {},
      textHasMore: false,
      textNextOffset: 0,
      textEncoding: "",
      textLoadingMore: false,
      textLoadedBytes: 0,
      textMoreError: "",
      textRequestId: 0,
      toast: "",
      toastTimer: null,
      tabs: TABS,
      skeletons: Array.from({ length: 12 }, (_, index) => index),
    };
  },

  computed: {
    sortLabel() {
      return (this.sortOptions.find((option) => option.value === this.sort) || this.sortOptions[0]).label;
    },

    groupLabel() {
      return (this.groupOptions.find((option) => option.value === this.groupBy) || this.groupOptions[0]).label;
    },

    renderEntries() {
      if (this.loading) {
        return this.skeletons.map((value, index) => ({
          type: "item",
          key: "skeleton-" + index,
          item: value,
        }));
      }
      if (this.groupBy === "none") {
        return this.pagedVisible.map((item) => ({
          type: "item",
          key: item.id,
          item,
        }));
      }
      const groups = new Map();
      for (const item of this.pagedVisible) {
        const info = this.groupInfo(item);
        if (!groups.has(info.key)) {
          groups.set(info.key, { ...info, items: [] });
        }
        groups.get(info.key).items.push(item);
      }
      const ordered = [...groups.values()].sort(
        (a, b) => a.order - b.order || collator.compare(a.label, b.label)
      );
      const entries = [];
      for (const group of ordered) {
        entries.push({
          type: "header",
          key: "group-" + group.key,
          label: group.label,
          count: group.items.length,
        });
        for (const item of group.items) {
          entries.push({ type: "item", key: item.id, item });
        }
      }
      return entries;
    },

    renderedEntries() {
      return this.renderEntries.slice(0, this.renderLimit);
    },

    renderHasMore() {
      return (
        !this.loading &&
        this.renderedEntries.length < this.renderEntries.length
      );
    },

    renderKey() {
      return [
        this.mode,
        this.tagFilters.join(","),
        this.query,
        this.sort,
        this.groupBy,
        this.page,
        this.pageSize,
        this.viewMode,
        this.ignoreClassified,
        this.items.length,
      ].join("|");
    },

    ignoreApplied() {
      return (
        this.ignoreClassified &&
        !this.mode.startsWith("custom") &&
        !this.mode.startsWith("tag:") &&
        this.mode !== "favorites"
      );
    },

    counts() {
      const result = {
        all: this.ignoreClassified
          ? this.items.filter((item) => !this.isClassified(item)).length
          : this.items.length,
      };
      result.favorites = this.items.filter((item) => !!item.favorite).length;
      for (const category of this.basicCategories) {
        result[category.key] = 0;
      }
      for (const tab of TABS) {
        if (result[tab.key] === undefined) result[tab.key] = 0;
      }
      for (const category of this.customCategories) {
        result[category.key] = 0;
      }
      for (const tag of this.tags) {
        result[`tag:${tag.id}`] = 0;
      }
      for (const item of this.items) {
        if (!this.ignoreClassified || !this.isClassified(item)) {
          const key = item.category && result[item.category] !== undefined
            ? item.category
            : kindBucket(item.kind);
          result[key] = (result[key] || 0) + 1;
        }
        for (const category of this.customCategories) {
          if (
            (category.extensions.length && category.extensions.includes(item.ext)) ||
            category.fileIds.includes(item.id)
          ) {
            result[category.key] += 1;
          }
        }
      }
      // 父分组汇总子分类数量
      const deepestFirst = [...this.customCategories].sort((a, b) => b.depth - a.depth);
      for (const category of deepestFirst) {
        if (category.parentKey) {
          result[category.parentKey] = (result[category.parentKey] || 0) + (result[category.key] || 0);
        }
      }
      for (const category of this.customCategories) {
        if (category.isGroup) {
          result[`custom_group:${category.id}`] = result[category.key] || 0;
        }
      }
      // 标签数量只统计“当前分类 + 当前搜索”范围内的文件，不叠加已选标签
      const tagScope = this.items.filter(
        (item) => this.matchesCategory(item) && this.matchesQuery(item)
      );
      const tagCounts = {};
      for (const item of tagScope) {
        for (const tagId of item.tag_ids || []) {
          tagCounts[tagId] = (tagCounts[tagId] || 0) + 1;
        }
      }
      for (const tag of this.tags) {
        result[`tag:${tag.id}`] = tagCounts[tag.id] || 0;
      }
      return result;
    },

    filtered() {
      let list = this.items.filter((item) => this.matchesCategory(item));
      const activeTags = this.activeTagFilters;
      if (activeTags.length) {
        const selected = new Set(activeTags);
        list = list.filter((item) => (item.tag_ids || []).some((id) => selected.has(id)));
      }
      return list.filter((item) => this.matchesQuery(item));
    },

    visible() {
      const comparators = {
        name: (a, b) => collator.compare(a.name, b.name) || collator.compare(a.folder, b.folder),
        mtime: (a, b) => b.mtime - a.mtime,
        size: (a, b) => b.size - a.size,
        duration: (a, b) => (b.duration || 0) - (a.duration || 0) || collator.compare(a.name, b.name),
      };
      const list = [...this.filtered].sort(comparators[this.sort] || comparators.name);
      if (this.groupBy === "name") {
        list.sort(
          (a, b) => collator.compare(a.name, b.name) || collator.compare(a.folder, b.folder)
        );
      } else if (this.groupBy === "time") {
        list.sort((a, b) => (b.mtime || 0) - (a.mtime || 0) || collator.compare(a.name, b.name));
      }
      return list;
    },

    filteredCount() {
      return this.filtered.length;
    },

    selectedCount() {
      return this.selectedIds.length;
    },

    visibleRoots() {
      return this.roots.filter((root) => !root.hidden);
    },

    activeTagFilters() {
      const known = new Set(this.tags.map((tag) => tag.id));
      return this.tagFilters.filter((id) => known.has(id));
    },

    loadingText() {
      if (this.scanPhase === "counting") {
        return "正在统计文件数量…";
      }
      if (this.scanPhase === "metadata") {
        return "正在读取媒体信息…";
      }
      if (this.scanPhase === "saving") {
        return "正在保存文件索引…";
      }
      if (this.scanTotal > 0) {
        return `正在扫描文件 ${this.scanFound} / ${this.scanTotal}`;
      }
      if (this.scanFound > 0) {
        return `正在扫描，已发现 ${this.scanFound} 个文件`;
      }
      if (this.loadingElapsed >= 5) {
        return "文件较多，正在并行扫描，请稍候…";
      }
      return "正在扫描资源目录…";
    },

    loadingPercent() {
      if (this.scanPhase === "counting") return null;
      const value = Number(this.scanPercent);
      if (!Number.isFinite(value)) return null;
      return Math.max(0, Math.min(99, Math.round(value)));
    },

    pageCount() {
      if (this.pageSize === "all") return 1;
      return Math.max(1, Math.ceil(this.visible.length / this.pageSize));
    },

    pagedVisible() {
      if (this.pageSize === "all") return this.visible;
      const start = (this.page - 1) * this.pageSize;
      return this.visible.slice(start, start + this.pageSize);
    },

    pageSizeLabel() {
      return this.pageSize === "all" ? "所有" : String(this.pageSize);
    },

    totalSizeText() {
      return fmtSize(this.items.reduce((sum, item) => sum + (Number(item.size) || 0), 0));
    },

    displayTotal() {
      return this.ignoreApplied ? this.filteredCount : this.items.length;
    },

    displayTotalSizeText() {
      if (!this.ignoreApplied) {
        return this.totalSizeText;
      }
      return fmtSize(
        this.filtered.reduce((sum, item) => sum + (Number(item.size) || 0), 0)
      );
    },

    playerIndex() {
      if (!this.current) return -1;
      return this.pagedVisible.findIndex((item) => item.id === this.current.id);
    },

    tourSteps() {
      const steps = [
        {
          selector: null,
          centered: true,
          title: "分类与标签",
          text:
            "左侧“分类”和“标签”面板只修改 AnyFile 的索引和归档关系，不会移动、重命名或删除磁盘文件。" +
            "右键文件可以新建分类/标签并直接添加；删除分类或标签只解除关联。分类还可以绑定扩展名自动匹配。",
        },
        {
          selector: ".search",
          title: "搜索文件",
          text: "搜索文件名、文件夹或类型，支持中文拼音。输入关键词后会立即筛选当前资源视图。",
        },
        {
          selector: ".sort-pair",
          title: "排序与分组",
          text: "排序决定文件顺序；分组可以按名称 A-Z、修改时间或资源目录分段显示。两个下拉菜单都支持展开选择。",
        },
        {
          selector: ".view-switch",
          title: "切换视图",
          text: "在网格视图和列表视图之间切换。网格适合看缩略图，列表适合快速浏览名称、大小和修改时间。",
        },
        ...(this.viewMode === "grid"
          ? [{
              selector: ".zoom",
              title: "调整缩略图大小",
              text: "拖动滑块或按住 Ctrl 滚动鼠标滚轮，可以调整网格中缩略图的密度。",
            }]
          : []),
        {
          selector: 'button[title*="静音"]',
          title: "全局静音",
          text: "同时静音所有正在播放的视频和音频，不会改变每个媒体自己的音量设置。",
        },
        {
          selector: ".settings-btn",
          title: "资源目录与设置",
          text: "管理资源目录、空间、分类、默认程序和主题。桌面上会打开同一个原生设置窗口。",
        },
        {
          selector: ".top-more",
          title: "更多选项",
          text: "刷新文件索引、设置记住播放进度和视图页面、切换双击打开方式，或重新打开使用引导。",
        },
        ...(this.visible.length
          ? [{
              selector: ".grid .card, .file-list .list-row",
              title: "文件卡片",
              text: "单击选中并在详情面板查看信息，双击打开预览；星标可收藏，右键可以打开文件、打开文件夹、复制路径、收藏或添加分类标签。",
            }]
          : []),
        {
          selector: ".pager",
          title: "分页与页大小",
          text: "切换页码或每页显示数量。设置会保存在界面状态中，下次打开继续使用。",
        },
      ];
      if (!this.tourOpen) return steps;
      return steps.filter((step) => {
        if (step.centered) return true;
        const element = document.querySelector(step.selector);
        if (!element) return false;
        const rect = element.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      });
    },
  },

  watch: {
    current(value) {
      document.body.classList.toggle(
        "no-scroll",
        Boolean(value) || Boolean(this.settingsOpen)
      );
    },
    settingsOpen(value) {
      document.body.classList.toggle(
        "no-scroll",
        Boolean(value) || Boolean(this.current)
      );
    },
    mode() {
      this.page = 1;
      this.pruneTagFilters();
      this.pruneSelection();
      this.publishState();
      this.scheduleSaveUiState();
    },
    sort() {
      this.page = 1;
      this.scheduleSaveUiState();
    },
    groupBy() {
      this.page = 1;
      this.scheduleSaveUiState();
    },
    viewMode() {
      this.$nextTick(this.updateToolbarOverflow);
    },
    query() {
      this.page = 1;
      this.pruneTagFilters();
      this.pruneSelection();
    },
    tagFilters() {
      this.pruneSelection();
    },
    pageSize() {
      this.page = 1;
      this.scheduleSaveUiState();
    },
    pageCount(value) {
      if (this.page > value) this.page = value;
    },
    items() {
      this.publishState();
    },
    density() {
      this.scheduleSaveUiState();
    },
    muted(value) {
      this.applyMediaMute();
      this.publishState();
      this.scheduleSaveUiState();
    },
    rememberPlayback() {
      this.publishState();
      this.scheduleSaveUiState();
    },
    rememberView() {
      this.scheduleSaveUiState();
    },
    ignoreClassified() {
      this.page = 1;
      this.pruneSelection();
      this.publishState();
      this.scheduleSaveUiState();
    },
    page() {
      this.scheduleSaveUiState();
    },
  },

  mounted() {
    this.init();
    window.addEventListener("keydown", this.onKeydown);
    window.addEventListener("wheel", this.onWheel, { passive: false });
    window.addEventListener("pagehide", this.flushUiState);
    this._scrollArea = document.querySelector(".content");
    if (this._scrollArea) {
      this._scrollArea.addEventListener("scroll", this.onContentScroll, { passive: true });
    }
    this._renderObserver =
      window.IntersectionObserver && this._scrollArea
        ? new IntersectionObserver(
            (entries) => {
              if (entries.some((entry) => entry.isIntersecting)) {
                this.loadMoreRendered();
              }
            },
            { root: this._scrollArea, rootMargin: "600px 0px" }
          )
        : null;
    this._unwatchRenderKey = this.$watch("renderKey", () => {
      this.renderLimit = RENDER_BATCH;
      this.$nextTick(this.observeRenderSentinel);
    });
    this._unwatchRenderMore = this.$watch("renderHasMore", () => {
      this.$nextTick(this.observeRenderSentinel);
    });
    this.$nextTick(this.observeRenderSentinel);
    document.addEventListener("pointerdown", this.onDocumentPointerDown, true);
    document.addEventListener("click", this.onDocumentClick);
    window.addEventListener("resize", this.updateToolbarOverflow);
    this.$nextTick(() => {
      this.updateToolbarOverflow();
      const host = this.$refs.toolbar?.parentElement;
      if (host && window.ResizeObserver) {
        this._toolbarObserver = new ResizeObserver(() => this.updateToolbarOverflow());
        this._toolbarObserver.observe(host);
      }
    });

    // 桌面端（PySide6）通过这个桥接对象反向控制页面
    window.anyfile = {
      setMode: (mode) => {
        const basic =
          TABS.some((tab) => tab.key === mode) ||
          this.basicCategories.some((category) => category.key === mode);
        if (
          basic ||
          String(mode) === "favorites" ||
          String(mode).startsWith("custom:") ||
          String(mode).startsWith("custom_group:") ||
          String(mode).startsWith("tag:")
        ) {
          this.page = 1;
          this.mode = mode;
          this.publishState();
          this.scheduleSaveUiState();
        }
      },
      refresh: () => this.load(true),
      reloadFavorites: async () => {
        await this.load(false, true);
      },
      toast: (message) => this.showToast(String(message || "")),
      close: () => this.close(),
      setMuted: (value) => this.setMuted(value),
      setTheme: (theme) => this.setTheme(theme),
      setIgnoreClassified: (value) => this.setIgnoreClassified(value),
      startTour: () => this.startTour(),
      selectOnly: (id) => {
        const item = this.items.find((entry) => entry.id === id);
        if (item) this.select(item);
      },
      toggleTag: (id, checked) => this.toggleTag(id, checked),
      setNote: (id, note) => this.setNote(id, note),
      reloadSpace: async (spaceId = "", spaceName = "") => {
        this.closeTour();
        if (this.current) this.close();
        if (spaceId) this.activeSpaceId = String(spaceId);
        if (spaceName) this.activeSpaceName = String(spaceName);
        this.loading = true;
        this.items = [];
        this.roots = [];
        this.library = {
          root: "",
          exists: true,
          count: 0,
          total_size: 0,
          scanned_at: "",
        };
        this.categoryTree = [];
        this.customCategories = [];
        this.tags = [];
        this.quickViews = [];
        this.mode = "all";
        this.tagFilters = [];
        this.query = "";
        this.queryInput = "";
        this.page = 1;
        this.selected = null;
        this.selectedIds = [];
        this.savedSelectedId = "";
        this.savedPage = 1;
        this.savedScrollY = 0;
        this.settingsOpen = false;
        this.contentRevision = 0;
        this.categoryRevision = "";
        this.tagRevision = "";
        document.body.classList.remove("no-scroll");
        this.publishState();
        await this.loadSpaces();
        await this.loadCategories();
        await this.loadTags();
        await this.loadBasicLabels();
        await this.loadQuickViews();
        await this.load(true);
        const revision = await this.fetchContentRevision();
        this.contentRevision = revision.revision;
        this.categoryRevision = revision.categories;
        this.tagRevision = revision.tags;
        this.publishState();
        this.scheduleSaveUiState();
      },
      reloadCategories: async () => {
        await this.loadCategories();
        await this.loadQuickViews();
        await this.load(true);
      },
      reloadTags: async () => {
        await this.loadTags();
        await this.load(true);
      },
      reloadQuickViews: async () => {
        await this.loadQuickViews();
        this.publishState();
      },
      reloadBasicLabels: async () => {
        await this.loadBasicLabels();
        await this.loadQuickViews();
        this.publishState();
      },
      openSettings: () => this.openSettings(),
      openById: (id) => {
        const item = this.items.find((entry) => entry.id === id);
        if (item) this.open(item);
      },
      consumePlayRequest: (nonce) => {
        if (this.playRequest && this.playRequest.nonce === nonce) {
          this.playRequest = null;
        }
      },
      openAdjacent: (id, delta) => {
        const playable = this.visible.filter(
          (entry) => entry.kind === "video" || entry.kind === "audio"
        );
        const index = playable.findIndex((entry) => entry.id === id);
        const next = playable[index + Number(delta)];
        if (next) this.open(next);
      },
    };
    this.publishState();
  },

  beforeUnmount() {
    this.closeTour();
    window.removeEventListener("keydown", this.onKeydown);
    window.removeEventListener("wheel", this.onWheel);
    window.removeEventListener("pagehide", this.flushUiState);
    window.removeEventListener("resize", this.updateToolbarOverflow);
    if (this._toolbarObserver) {
      this._toolbarObserver.disconnect();
      this._toolbarObserver = null;
    }
    if (this._scrollArea) {
      this._scrollArea.removeEventListener("scroll", this.onContentScroll);
      this._scrollArea = null;
    }
    if (this._renderObserver) {
      this._renderObserver.disconnect();
      this._renderObserver = null;
    }
    if (this._unwatchRenderKey) {
      this._unwatchRenderKey();
      this._unwatchRenderKey = null;
    }
    if (this._unwatchRenderMore) {
      this._unwatchRenderMore();
      this._unwatchRenderMore = null;
    }
    document.removeEventListener("pointerdown", this.onDocumentPointerDown, true);
    document.removeEventListener("click", this.onDocumentClick);
    clearTimeout(this.uiTimer);
    clearTimeout(this._queryTimer);
    clearInterval(this._revisionTimer);
    clearInterval(this._uiCommandTimer);
    this.unbindImageViewer();
  },

  methods: {
    async init() {
      document.documentElement.dataset.theme = this.theme;
      await this.loadSpaces();
      await this.loadUiState();
      await this.loadCategories();
      await this.loadTags();
      await this.loadBasicLabels();
      await this.loadQuickViews();
      await this.load();
      this.restoreSelection();
      const initialRevision = await this.fetchContentRevision();
      this.contentRevision = initialRevision.revision;
      this.categoryRevision = initialRevision.categories;
      this.tagRevision = initialRevision.tags;
      this.startRevisionWatch();
      this.startUiCommandWatch();
    },

    async loadSpaces() {
      try {
        const response = await fetch("/api/spaces", { headers: { Accept: "application/json" } });
        const data = await response.json();
        this.spaces = Array.isArray(data.spaces) ? data.spaces : [];
        this.activeSpaceId = String(data.active || "default");
        this.activeSpaceName = String(data.active_name || "默认空间");
      } catch {
        this.spaces = [];
      }
    },

    async loadCategories() {
      try {
        const response = await fetch("/api/categories", { headers: { Accept: "application/json" } });
        const data = await response.json();
        this.categoryTree = Array.isArray(data.tree) ? data.tree : [];
        const flat = [];
        const walk = (nodes, parentKey, depth) => {
          for (const node of nodes) {
            const key = `custom:${node.id}`;
            flat.push({
              key,
              id: node.id,
              name: node.name,
              extensions: Array.isArray(node.extensions) ? node.extensions : [],
              fileIds: Array.isArray(node.file_ids) ? node.file_ids : [],
              isGroup: !!node.is_group,
              parentKey,
              depth,
            });
            walk(node.children || [], key, depth + 1);
          }
        };
        walk(this.categoryTree, null, 0);
        this.customCategories = flat;
        if (this.mode.startsWith("custom:")) {
          if (!flat.some((category) => category.key === this.mode && !category.isGroup)) {
            this.mode = "all";
          }
        } else if (this.mode.startsWith("custom_group:")) {
          const groupId = Number(this.mode.slice("custom_group:".length));
          if (!flat.some((category) => category.id === groupId && category.isGroup)) {
            this.mode = "all";
          }
        }
      } catch {
        /* 分类读取失败不影响主列表 */
      }
    },

    async loadTags() {
      try {
        const response = await fetch("/api/tags", { headers: { Accept: "application/json" } });
        const data = await response.json();
        this.tags = Array.isArray(data.tags) ? data.tags : [];
        const beforeFilters = this.tagFilters.join(",");
        const knownTags = new Set(this.tags.map((tag) => tag.id));
        this.tagFilters = this.tagFilters.filter((id) => knownTags.has(id));
        if (!this.tags.length) this.tagFilters = [];
        if (beforeFilters !== this.tagFilters.join(",")) {
          this.publishState();
          this.scheduleSaveUiState();
        }
        if (this.mode.startsWith("tag:") && !this.tags.some((tag) => `tag:${tag.id}` === this.mode)) {
          this.mode = "all";
        }
      } catch {
        /* 标签读取失败不影响主列表 */
      }
    },

    async loadBasicLabels() {
      try {
        const response = await fetch("/api/basic-categories", { headers: { Accept: "application/json" } });
        const data = await response.json();
        this.basicCategories = Array.isArray(data.categories) ? data.categories : [];
        this.basicLabels = Object.fromEntries(
          this.basicCategories.map((category) => [category.key, category.name])
        );
      } catch {
        /* 忽略 */
      }
    },

    async loadQuickViews() {
      try {
        const response = await fetch("/api/quick-views", { headers: { Accept: "application/json" } });
        const data = await response.json();
        const visibleBasic = this.basicCategories.filter((category) => !category.hidden);
        const valid = new Set([
          ...visibleBasic.map((category) => category.key),
          ...this.customCategories.map((category) => category.key),
          ...this.tags.map((tag) => `tag:${tag.id}`),
        ]);
        const views = Array.isArray(data.views) ? data.views : [];
        this.quickViews = views.filter((mode) => valid.has(mode));
        const modeExists =
          this.mode === "all" ||
          this.mode === "favorites" ||
          visibleBasic.some((category) => category.key === this.mode) ||
          this.customCategories.some(
            (category) =>
              category.key === this.mode ||
              `custom_group:${category.id}` === this.mode
          ) ||
          this.tags.some((tag) => `tag:${tag.id}` === this.mode);
        if (this.quickViews.length && !this.quickViews.includes(this.mode) && !modeExists) {
          this.mode = this.quickViews[0];
        } else if (!this.quickViews.length && !modeExists) {
          this.mode = "all";
        }
      } catch {
        /* 忽略 */
      }
    },

    async loadUiState() {
      try {
        const response = await fetch("/api/ui-state", { headers: { Accept: "application/json" } });
        const data = await response.json();
        const state = data.state || {};
        const rememberView =
          typeof state.rememberView === "boolean" ? state.rememberView : true;
        this.rememberView = rememberView;
        const savedSpace = String(state.spaceId || "");
        const sameSpace = !savedSpace || savedSpace === this.activeSpaceId;
        if (rememberView && sameSpace && typeof state.mode === "string" && state.mode) {
          this.mode = state.mode;
        }
        if (["name", "mtime", "size", "duration"].includes(state.sort)) {
          this.sort = state.sort;
        }
        if (["none", "name", "time", "root"].includes(state.groupBy)) {
          this.groupBy = state.groupBy;
        }
        const density = Number(state.density);
        if (density >= 180 && density <= 560) this.density = density;
        if (state.viewMode === "list" || state.viewMode === "grid") {
          this.viewMode = state.viewMode;
        }
        if (typeof state.muted === "boolean") this.muted = state.muted;
        if (typeof state.doubleClickDefault === "boolean") {
          this.doubleClickDefault = state.doubleClickDefault;
        }
        if (typeof state.rememberPlayback === "boolean") {
          this.rememberPlayback = state.rememberPlayback;
        }
        if (typeof state.ignoreClassified === "boolean") {
          this.ignoreClassified = state.ignoreClassified;
        }
        if (state.pageSize === "all") {
          this.pageSize = "all";
        } else {
          const pageSize = Number(state.pageSize);
          this.pageSize = [50, 100, 200, 500].includes(pageSize) ? pageSize : 50;
        }
        if (sameSpace && Array.isArray(state.tagFilters)) {
          this.tagFilters = state.tagFilters.map(Number).filter((id) => Number.isFinite(id));
        }
        if (this.rememberView && sameSpace) {
          const page = Number(state.page);
          this.savedPage = Number.isFinite(page) && page > 0 ? page : 1;
          const scrollY = Number(state.scrollY);
          this.savedScrollY = Number.isFinite(scrollY) && scrollY > 0 ? scrollY : 0;
          if (typeof state.selectedId === "string") this.savedSelectedId = state.selectedId;
        }
      } catch {
        /* 状态读不到不影响使用 */
      }
      this.uiReady = true;
    },

    restoreSelection() {
      if (this.rememberView) {
        this.page = Math.min(this.pageCount, Math.max(1, this.savedPage || 1));
        if (this.savedScrollY > 0) {
          requestAnimationFrame(() => {
            const area = document.querySelector(".content");
            if (area) area.scrollTop = this.savedScrollY;
          });
        }
      }
      if (!this.savedSelectedId) return;
      const item = this.visible.find((entry) => entry.id === this.savedSelectedId);
      if (item) {
        this.selectedIds = [item.id];
        this.selected = item;
        this.publishState();
      }
    },

    scheduleSaveUiState() {
      if (!this.uiReady) return;
      clearTimeout(this.uiTimer);
      this.uiTimer = setTimeout(() => this.saveUiState(), 350);
    },

    onContentScroll(event) {
      this.scheduleSaveUiState();
      const target = event.currentTarget;
      if (!target) return;
      if (target.scrollTop + target.clientHeight >= target.scrollHeight - 700) {
        this.loadMoreRendered();
      }
    },

    loadMoreRendered() {
      if (this.loading || !this.renderHasMore) return;
      this.renderLimit = Math.min(
        this.renderEntries.length,
        this.renderLimit + RENDER_BATCH
      );
      this.$nextTick(this.observeRenderSentinel);
    },

    observeRenderSentinel() {
      if (!this._renderObserver) return;
      this._renderObserver.disconnect();
      const sentinel = this.$refs.renderSentinel;
      if (sentinel && this.renderHasMore) {
        this._renderObserver.observe(sentinel);
      }
    },

    flushUiState() {
      clearTimeout(this.uiTimer);
      this.saveUiState();
    },

    async saveUiState() {
      const state = {
        sort: this.sort,
        groupBy: this.groupBy,
        viewMode: this.viewMode,
        spaceId: this.activeSpaceId,
        density: this.density,
        muted: this.muted,
        doubleClickDefault: this.doubleClickDefault,
        rememberPlayback: this.rememberPlayback,
        rememberView: this.rememberView,
        ignoreClassified: this.ignoreClassified,
        pageSize: this.pageSize,
        tagFilters: this.tagFilters,
      };
      if (this.rememberView) {
        state.mode = this.mode;
        state.page = this.page;
        state.selectedId = this.selectedIds.length === 1 ? this.selectedIds[0] : "";
        const area = document.querySelector(".content");
        state.scrollY = Math.round((area ? area.scrollTop : 0) || 0);
      }
      try {
        await fetch("/api/ui-state", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ state }),
          keepalive: true,
        });
      } catch {
        /* 忽略网络错误 */
      }
    },

    startLoadingFeedback() {
      this.stopLoadingFeedback();
      this.loadingStartedAt = Date.now();
      this.loadingElapsed = 0;
      this.scanFound = 0;
      this.scanDirs = 0;
      this.scanTotal = 0;
      this.scanPercent = null;
      this.scanPhase = "counting";
      this._loadingTimer = window.setInterval(() => {
        this.loadingElapsed = Math.max(
          0,
          Math.round((Date.now() - this.loadingStartedAt) / 100) / 10
        );
      }, 250);
      this._scanTimer = window.setInterval(() => this.pollScanStatus(), 700);
      this.pollScanStatus();
    },

    stopLoadingFeedback() {
      if (this._loadingTimer) {
        window.clearInterval(this._loadingTimer);
        this._loadingTimer = null;
      }
      if (this._scanTimer) {
        window.clearInterval(this._scanTimer);
        this._scanTimer = null;
      }
    },

    async pollScanStatus() {
      try {
        const response = await fetch("/api/scan-status", {
          headers: { Accept: "application/json" },
        });
        if (!response.ok) return;
        const data = await response.json();
        this.scanFound = Number(data.files) || 0;
        this.scanDirs = Number(data.dirs) || 0;
        this.scanTotal = Number(data.total_files) || 0;
        this.scanPercent = Number.isFinite(Number(data.percent))
          ? Number(data.percent)
          : null;
        this.scanPhase = String(data.phase || "");
      } catch {
        /* 扫描状态不可用时保持动画 */
      }
    },

    async load(force = false, silent = false) {
      if (!silent) {
        this.loading = true;
        this.error = "";
        this.startLoadingFeedback();
      }
      try {
        const response = await fetch(`/api/files${force ? "?refresh=1" : ""}`, {
          headers: { Accept: "application/json" },
        });
        if (!response.ok) throw new Error(`服务器返回 ${response.status}`);
        const data = await response.json();
        const currentId = this.current?.id;
        const previousItems = new Map(this.items.map((item) => [item.id, item]));
        const incomingItems = Array.isArray(data.items) ? data.items : [];
        this.items = incomingItems.map((item) => {
          const previous = previousItems.get(item.id);
          if (previous && previous.thumb && previous.thumb === item.thumb) {
            // 静默刷新时浏览器不会对相同 src 重新触发 load；继承已加载状态，避免缩略图变透明。
            if (previous.thumbLoaded) item.thumbLoaded = true;
            if (previous.thumbFailed) item.thumbFailed = true;
          }
          return item;
        });
        this.pruneTagFilters();
        const validIds = this.selectedIds.filter((id) => this.items.some((item) => item.id === id));
        this.selectedIds = validIds;
        if (validIds.length === 1) {
          this.selected = this.items.find((item) => item.id === validIds[0]) || null;
        } else if (!validIds.length) {
          this.selected = null;
        }
        this.roots = Array.isArray(data.roots) ? data.roots : [];
        this.current = currentId ? this.items.find((item) => item.id === currentId) || null : null;
        if (!this.current) document.body.classList.remove("no-scroll");
        this.library = {
          root: data.root || "",
          exists: data.exists !== false,
          count: data.count || 0,
          total_size: data.total_size || 0,
          scanned_at: data.scanned_at || "",
        };
      } catch (err) {
        if (!silent) this.error = `读取文件库失败：${err.message}`;
      } finally {
        if (!silent) {
          this.loading = false;
          this.stopLoadingFeedback();
        }
        this.publishState();
      }
    },

    async fetchContentRevision() {
      try {
        const response = await fetch("/api/revision", { headers: { Accept: "application/json" } });
        const data = await response.json();
        const revision = Number(data.revision);
        return {
          revision: Number.isFinite(revision) ? revision : this.contentRevision,
          categories: String(data.categories || ""),
          tags: String(data.tags || ""),
        };
      } catch {
        return {
          revision: this.contentRevision,
          categories: this.categoryRevision,
          tags: this.tagRevision,
        };
      }
    },

    startRevisionWatch() {
      clearInterval(this._revisionTimer);
      this._revisionTimer = setInterval(() => this.pollContentRevision(), 1200);
    },

    async pollContentRevision() {
      if (this._syncingRemote || this.loading || document.hidden) return;
      const next = await this.fetchContentRevision();
      if (next.revision === this.contentRevision) return;
      this.contentRevision = next.revision;
      this.categoryRevision = next.categories;
      this.tagRevision = next.tags;
      this._syncingRemote = true;
      try {
        await Promise.all([
          this.loadCategories(),
          this.loadTags(),
          this.loadBasicLabels(),
        ]);
        await this.loadQuickViews();
        await this.load(false, true);
        const refreshed = await this.fetchContentRevision();
        this.contentRevision = refreshed.revision;
        this.categoryRevision = refreshed.categories;
        this.tagRevision = refreshed.tags;
      } finally {
        this._syncingRemote = false;
      }
    },

    startUiCommandWatch() {
      clearInterval(this._uiCommandTimer);
      this._uiCommandTimer = setInterval(() => this.pollUiCommand(), 700);
    },

    async pollUiCommand() {
      if (this._uiCommandBusy) return;
      this._uiCommandBusy = true;
      let command = null;
      try {
        const response = await fetch("/api/ui/commands/next", {
          headers: { Accept: "application/json" },
        });
        const data = await response.json();
        command = data.command || null;
        if (command) {
          const result = await this.applyUiCommand(command);
          await fetch(`/api/ui/commands/${command.id}/result`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ok: true, result }),
          });
        }
      } catch (error) {
        if (command) {
          try {
            await fetch(`/api/ui/commands/${command.id}/result`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ ok: false, result: { error: String(error) } }),
            });
          } catch {
            /* 忽略 */
          }
        }
      } finally {
        this._uiCommandBusy = false;
      }
    },

    async applyUiCommand(command) {
      const action = command.action;
      const args = command.args || {};
      if (action === "set_mode") {
        const mode = String(args.mode || "");
        if (!mode) throw new Error("缺少 mode");
        const valid =
          TABS.some((tab) => tab.key === mode) ||
          this.basicCategories.some((category) => category.key === mode) ||
          this.customCategories.some((category) => category.key === mode) ||
          mode === "favorites" ||
          mode.startsWith("custom_group:") ||
          this.tags.some((tag) => `tag:${tag.id}` === mode);
        if (!valid) throw new Error("无效分类");
        this.page = 1;
        this.mode = mode;
        return { mode: this.mode };
      }
      if (action === "set_view_mode") {
        const mode = String(args.view_mode || "");
        if (!["grid", "list"].includes(mode)) throw new Error("无效视图模式");
        this.setViewMode(mode);
        return { view_mode: this.viewMode };
      }
      if (action === "set_tag_filters") {
        const values = Array.isArray(args.tag_filters) ? args.tag_filters : [];
        const allowed = new Set(this.tags.map((tag) => Number(tag.id)));
        this.tagFilters = values
          .map(Number)
          .filter((id) => Number.isFinite(id) && allowed.has(id));
        return { tag_filters: this.tagFilters };
      }
      if (action === "select_file") {
        const item = this.items.find((entry) => entry.id === String(args.file_id || ""));
        if (!item) throw new Error("文件不存在");
        this.select(item);
        return { file_id: item.id, name: item.name };
      }
      if (action === "open_file") {
        const item = this.items.find((entry) => entry.id === String(args.file_id || ""));
        if (!item) throw new Error("文件不存在");
        this.open(item);
        return { file_id: item.id, name: item.name };
      }
      if (action === "close_viewer") {
        this.close();
        return { closed: true };
      }
      if (action === "set_query") {
        this.queryInput = String(args.query || "");
        this.query = this.queryInput.trim();
        this.page = 1;
        return { query: this.query };
      }
      if (action === "set_sort") {
        const sort = String(args.sort || "");
        if (!["name", "mtime", "size", "duration"].includes(sort)) {
          throw new Error("无效排序");
        }
        this.sort = sort;
        return { sort };
      }
      if (action === "set_page") {
        this.goPage(Number(args.page) || 1);
        return { page: this.page };
      }
      if (action === "set_density") {
        this.density = Math.min(560, Math.max(180, Number(args.density) || this.density));
        return { density: this.density };
      }
      if (action === "clear_filters") {
        this.tagFilters = [];
        this.queryInput = "";
        this.query = "";
        this.page = 1;
        return { cleared: true };
      }
      if (action === "refresh") {
        await this.load(true);
        return { total: this.items.length };
      }
      if (action === "open_settings") {
        this.openSettings();
        return { opened: true };
      }
      throw new Error(`未知页面操作：${action}`);
    },

    queueQuery() {
      clearTimeout(this._queryTimer);
      this._queryTimer = setTimeout(() => {
        this.query = this.queryInput.trim();
        this.page = 1;
      }, 160);
    },

    clearQuery() {
      clearTimeout(this._queryTimer);
      this.queryInput = "";
      this.query = "";
      this.page = 1;
    },

    clearTagFilters() {
      this.tagFilters = [];
      this.publishState();
      this.scheduleSaveUiState();
    },

    modeLabel(mode) {
      if (mode === "favorites") return "\u6536\u85cf";
      const basic = this.basicCategories.find((category) => category.key === mode);
      if (basic) return basic.name || mode;
      if (mode.startsWith("custom_group:")) {
        const groupId = Number(mode.slice("custom_group:".length));
        const group = this.customCategories.find((entry) => entry.id === groupId);
        if (group) return group.name;
      }
      if (mode.startsWith("custom:")) {
        const category = this.customCategories.find((entry) => entry.key === mode);
        if (category) return category.name;
      }
      if (mode.startsWith("tag:")) {
        const tag = this.tags.find((entry) => `tag:${entry.id}` === mode);
        if (tag) return tag.name;
      }
      return "";
    },

    async toggleRootHidden(root, visible) {
      try {
        const response = await fetch(`/api/roots/${root.id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ hidden: !visible }),
        });
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.error || "切换失败");
        this.roots = Array.isArray(data.roots) ? data.roots : this.roots;
        await this.load(true);
      } catch (err) {
        this.error = `切换资源目录失败：${err.message}`;
      }
    },

    dragStart(item, event) {
      if (!item || !event?.dataTransfer) return;
      if (!this.selectedIds.includes(item.id)) {
        this.select(item);
      }
      const ids = this.selectedIds.includes(item.id)
        ? [...this.selectedIds]
        : [item.id];
      this._dragFileIds = ids;
      const payload = `anyfile-files:${ids.join(",")}`;
      event.dataTransfer.effectAllowed = "copy";
      event.dataTransfer.setData("text/plain", payload);
      try {
        event.dataTransfer.setData(
          "application/x-anyfile-files",
          JSON.stringify(ids)
        );
      } catch {
        /* 某些平台只支持 text/plain */
      }
    },

    dragEnd() {
      this._dragFileIds = null;
    },

    pruneTagFilters() {
      if (!this.tagFilters.length) return;
      const used = new Set();
      for (const item of this.items) {
        for (const tagId of item.tag_ids || []) used.add(tagId);
      }
      const kept = this.tagFilters.filter(
        (id) => used.has(id) && (this.counts[`tag:${id}`] || 0) > 0
      );
      if (kept.length !== this.tagFilters.length) {
        this.tagFilters = kept;
        this.publishState();
        this.scheduleSaveUiState();
      }
    },

    pruneSelection() {
      const visibleIds = new Set(this.visible.map((entry) => entry.id));
      const next = this.selectedIds.filter((id) => visibleIds.has(id));
      if (next.length !== this.selectedIds.length) {
        this.selectedIds = next;
      }
      if (this.selected && !visibleIds.has(this.selected.id)) {
        this.selected = null;
      }
    },

    select(item, event) {
      if (!item || !item.id) return;
      const toggle = Boolean(event && (event.ctrlKey || event.metaKey));
      const range = Boolean(event && event.shiftKey);
      if (range) {
        const ordered = this.visible.map((entry) => entry.id);
        const anchorIndex = ordered.indexOf(this.selectionAnchorId);
        const targetIndex = ordered.indexOf(item.id);
        if (anchorIndex >= 0 && targetIndex >= 0) {
          const start = Math.min(anchorIndex, targetIndex);
          const end = Math.max(anchorIndex, targetIndex);
          this.selectedIds = ordered.slice(start, end + 1);
        } else {
          this.selectedIds = [item.id];
          this.selectionAnchorId = item.id;
        }
      } else if (toggle) {
        const ids = new Set(this.selectedIds);
        if (ids.has(item.id)) {
          ids.delete(item.id);
        } else {
          ids.add(item.id);
        }
        this.selectedIds = [...ids];
        this.selectionAnchorId = item.id;
      } else {
        this.selectedIds = [item.id];
        this.selectionAnchorId = item.id;
      }
      this.selected =
        this.selectedIds.length === 1
          ? this.items.find((entry) => entry.id === this.selectedIds[0]) || null
          : null;
      this.publishState();
      this.scheduleSaveUiState();
    },

    selectAll() {
      const items = this.pagedVisible;
      if (!items.length) return;
      this.selectedIds = items.map((item) => item.id);
      this.selected = null;
      this.publishState();
      this.scheduleSaveUiState();
    },

    open(item, fromDoubleClick = false) {
      if (!item || !item.id) return;
      this.selectedIds = [item.id];
      this.selectionAnchorId = item.id;
      this.selected = item;
      if (fromDoubleClick && this.doubleClickDefault) {
        this.openWithDefault(item);
        return;
      }

      // 桌面端（PySide6）用 QtMultimedia 原生播放器，避开 QtWebEngine 缺少 H.264 的问题
      if (window.__anyfileDesktop && (item.kind === "video" || item.kind === "audio")) {
        const playable = this.visible.filter(
          (entry) => entry.kind === "video" || entry.kind === "audio"
        );
        const index = playable.findIndex((entry) => entry.id === item.id);
        this.playRequest = {
          id: item.id,
          name: item.name,
          kind: item.kind,
          stream: item.stream,
          path: item.path,
          hasPrev: index > 0,
          hasNext: index >= 0 && index < playable.length - 1,
          queue: playable.map((entry) => ({
            id: entry.id,
            name: entry.name,
            kind: entry.kind,
            stream: entry.stream,
            path: entry.path,
          })),
          nonce: Date.now(),
        };
        this.publishState();
        return;
      }

      this.current = item;
      this.playbackError = false;
      this.imageError = false;
      this.imageLoading = item.kind === "image";
      this.resetImageView();
      if (item.kind === "image") this.bindImageViewer();
      else this.unbindImageViewer();
      this.textContent = "";
      this.textError = "";
      this.textTruncated = false;
      this.textFormat = "";
      this.textMeta = {};
      if (this.isTextFile(item)) {
        this.loadText(item);
      }
      document.body.classList.add("no-scroll");
      this.$nextTick(() => this.applyMediaMute());
      this.publishState();
      this.scheduleSaveUiState();
    },

    async openWithDefault(item) {
      this.publishState();
      this.scheduleSaveUiState();
      try {
        const response = await fetch(`/api/open/${item.id}`, { method: "POST" });
        const data = await response.json();
        this.showToast(data.ok ? "已用默认程序打开" : "打开失败，请检查默认程序");
      } catch {
        this.showToast("打开失败，服务可能已停止");
      }
    },

    close() {
      this.current = null;
      this.playbackError = false;
      this.imageError = false;
      this.imageLoading = item.kind === "image";
      this.resetImageView();
      if (item.kind === "image") this.bindImageViewer();
      else this.unbindImageViewer();
      this.textContent = "";
      this.textError = "";
      this.textTruncated = false;
      this.textRequestId += 1;
      document.body.classList.remove("no-scroll");
      this.publishState();
    },

    step(offset) {
      const next = this.pagedVisible[this.playerIndex + offset];
      if (!next) return;
      this.selected = next;
      this.current = next;
      this.playbackError = false;
      this.imageError = false;
      this.imageLoading = item.kind === "image";
      this.resetImageView();
      if (item.kind === "image") this.bindImageViewer();
      else this.unbindImageViewer();
      this.textContent = "";
      this.textError = "";
      this.textTruncated = false;
      if (this.isTextFile(next)) {
        this.loadText(next);
      }
      this.publishState();
    },

    unbindImageViewer() {
      this.removeImagePanListener();
      if (this._imageAbort) {
        this._imageAbort.abort();
        this._imageAbort = null;
      }
      if (this._imageRaf) {
        cancelAnimationFrame(this._imageRaf);
        this._imageRaf = null;
      }
    },

    bindImageViewer() {
      this.unbindImageViewer();
      this.$nextTick(() => {
        if (!this.current || this.current.kind !== "image") return;
        const body = document.querySelector(".viewer-body.image");
        if (!body) return;
        const controller = new AbortController();
        this._imageAbort = controller;
        const options = { signal: controller.signal };
        body.addEventListener(
          "wheel",
          (event) => {
            if (event.cancelable) event.preventDefault();
            this.onImageWheel(event);
          },
          { passive: false, signal: controller.signal }
        );
        body.addEventListener(
          "mousedown",
          (event) => {
            if (event.button !== 1) return;
            event.preventDefault();
            this.startImagePan(event);
          },
          options
        );
        body.addEventListener(
          "auxclick",
          (event) => event.preventDefault(),
          options
        );
        body.addEventListener(
          "dblclick",
          (event) => {
            event.stopPropagation();
            this.resetImageView();
          },
          options
        );
        window.addEventListener(
          "mouseup",
          () => this.stopImagePan(),
          { signal: controller.signal }
        );
      });
    },

    onImageLoaded() {
      this.imageLoading = false;
      this.resetImageView();
      this.applyImageTransform();
    },

    onImageError() {
      this.imageLoading = false;
      this.imageError = true;
    },

    resetImageView() {
      if (this._imageRaf) {
        cancelAnimationFrame(this._imageRaf);
        this._imageRaf = null;
      }
      this.imageScale = 1;
      this.imageX = 0;
      this.imageY = 0;
      this.imageDragging = false;
      this.applyImageTransform();
    },

    applyImageTransform() {
      const img = document.querySelector(".viewer-body.image img");
      if (!img) return;
      if (this.imageScale === 1 && this.imageX === 0 && this.imageY === 0) {
        img.style.transform = "none";
      } else {
        img.style.transform = `translate3d(${this.imageX}px, ${this.imageY}px, 0) scale(${this.imageScale})`;
      }
      const body = img.closest(".viewer-body.image");
      if (body) {
        body.classList.toggle("zoomed", this.imageScale !== 1);
        body.classList.toggle("dragging", this.imageDragging);
      }
    },

    scheduleImageTransform() {
      if (this._imageRaf) return;
      this._imageRaf = requestAnimationFrame(() => {
        this._imageRaf = null;
        this.applyImageTransform();
      });
    },

    onImageWheel(event) {
      if (!this.current || this.current.kind !== "image") return;
      event.preventDefault();
      const oldScale = this.imageScale;
      const factor = event.deltaY < 0 ? 1.12 : 1 / 1.12;
      const nextScale = Math.min(8, Math.max(0.25, oldScale * factor));
      if (nextScale === oldScale) return;
      const rect = event.currentTarget.getBoundingClientRect();
      const centerX = rect.left + rect.width / 2;
      const centerY = rect.top + rect.height / 2;
      const dx = event.clientX - centerX - this.imageX;
      const dy = event.clientY - centerY - this.imageY;
      const ratio = nextScale / oldScale;
      this.imageX += dx * (1 - ratio);
      this.imageY += dy * (1 - ratio);
      this.imageScale = nextScale;
      this.scheduleImageTransform();
    },

    removeImagePanListener() {
      if (this._imagePanMoveHandler) {
        window.removeEventListener("mousemove", this._imagePanMoveHandler);
        this._imagePanMoveHandler = null;
      }
    },

    startImagePan(event) {
      if (!this.current || this.current.kind !== "image") return;
      event.preventDefault();
      this.removeImagePanListener();
      this.imageDragging = true;
      this.imagePanStartX = event.clientX;
      this.imagePanStartY = event.clientY;
      this.imageOriginX = this.imageX;
      this.imageOriginY = this.imageY;
      this._imagePanMoveHandler = (moveEvent) => this.onImagePanMove(moveEvent);
      window.addEventListener("mousemove", this._imagePanMoveHandler, { passive: false });
      this.applyImageTransform();
    },

    onImagePanMove(event) {
      if (!this.imageDragging) return;
      event.preventDefault();
      this.imageX = this.imageOriginX + (event.clientX - this.imagePanStartX);
      this.imageY = this.imageOriginY + (event.clientY - this.imagePanStartY);
      this.scheduleImageTransform();
    },

    stopImagePan() {
      this.removeImagePanListener();
      if (!this.imageDragging) return;
      this.imageDragging = false;
      this.applyImageTransform();
    },

    textFormatLabel() {
      return {
        docx: "Word 文档",
        xlsx: "Excel 表格",
        pptx: "PowerPoint",
        markdown: "Markdown",
        csv: "CSV 表格",
        code: "代码",
        text: "纯文本",
      }[this.textFormat] || "文档";
    },

    textMetaLabel() {
      const meta = this.textMeta || {};
      if (meta.paragraphs) return `${meta.paragraphs} 段`;
      if (meta.slides) return `${meta.slides} 页`;
      if (meta.sheets) return `${meta.sheets} 个工作表`;
      if (meta.bytes) return `${(meta.bytes / 1024).toFixed(1)} KB`;
      return "";
    },

    isTextFile(item) {
      const extensions = new Set([
        "txt", "md", "markdown", "log", "json", "js", "mjs", "ts", "tsx",
        "css", "scss", "html", "htm", "xml", "yaml", "yml", "ini", "toml",
        "csv", "tsv", "py", "java", "c", "h", "cpp", "hpp", "cs", "rs",
        "go", "sh", "bat", "cmd", "ps1", "sql", "conf", "cfg", "properties",
        "srt", "ass", "vtt", "docx", "xlsx", "pptx",
      ]);
      return !!item && extensions.has(String(item.ext || "").toLowerCase());
    },

    async loadText(item) {
      const requestId = ++this.textRequestId;
      this.textLoading = true;
      this.textContent = "";
      this.textError = "";
      this.textTruncated = false;
      this.textFormat = "";
      this.textMeta = {};
      this.textHasMore = false;
      this.textNextOffset = 0;
      this.textEncoding = "";
      this.textLoadingMore = false;
      this.textLoadedBytes = 0;
      this.textMoreError = "";
      try {
        const response = await fetch(`/api/document/${item.id}`, { cache: "no-store" });
        const data = await response.json();
        if (requestId !== this.textRequestId || this.current?.id !== item.id) return;
        if (!response.ok || !data.ok) {
          this.textError = data.error || "无法读取文本";
        } else {
          this.textContent = data.text || "";
          this.textTruncated = !!data.truncated;
          this.textFormat = data.format || "";
          this.textMeta = data.meta || {};
          this.textHasMore = data.has_more === true;
          this.textNextOffset = Number(data.next_offset) || 0;
          this.textEncoding = String(data.encoding || "");
          this.textLoadedBytes = this.textNextOffset;
        }
      } catch {
        if (requestId === this.textRequestId) {
          this.textError = "无法读取文本，服务可能已停止";
        }
      } finally {
        if (requestId === this.textRequestId) {
          this.textLoading = false;
        }
      }
    },

    async loadMoreText() {
      if (this.textLoadingMore || !this.textHasMore || !this.current) return;
      const itemId = this.current.id;
      const requestId = this.textRequestId;
      this.textLoadingMore = true;
      this.textMoreError = "";
      try {
        const query =
          `?offset=${encodeURIComponent(this.textNextOffset)}` +
          `&encoding=${encodeURIComponent(this.textEncoding)}`;
        const response = await fetch(`/api/document/${itemId}${query}`, {
          cache: "no-store",
        });
        const data = await response.json();
        if (requestId !== this.textRequestId || this.current?.id !== itemId) return;
        if (!response.ok || !data.ok) {
          this.textMoreError = data.error || "加载更多失败";
          return;
        }
        this.textContent += data.text || "";
        this.textHasMore = data.has_more === true;
        this.textNextOffset = Number(data.next_offset) || 0;
        this.textEncoding = String(data.encoding || this.textEncoding);
        this.textLoadedBytes = this.textNextOffset;
      } catch {
        if (requestId === this.textRequestId) {
          this.textMoreError = "加载更多失败，服务可能已停止";
        }
      } finally {
        if (requestId === this.textRequestId) {
          this.textLoadingMore = false;
        }
      }
    },

    onTextViewerScroll(event) {
      const target = event.target;
      if (!target || !this.textHasMore || this.textLoadingMore || this.textMoreError) return;
      if (target.scrollTop + target.clientHeight >= target.scrollHeight - 160) {
        this.loadMoreText();
      }
    },

    toggleMute() {
      this.muted = !this.muted;
    },

    setMuted(value) {
      this.muted = !!value;
    },

    setIgnoreClassified(value) {
      this.ignoreClassified = !!value;
    },

    setTheme(theme) {
      this.theme = theme === "light" ? "light" : "dark";
      document.documentElement.dataset.theme = this.theme;
    },

    setNote(id, note) {
      const text = String(note || "");
      const item = this.items.find((entry) => entry.id === id);
      if (item) item.note = text;
      if (this.selected?.id === id) this.selected.note = text;
      if (this.current?.id === id) this.current.note = text;
    },

    toggleTag(id, checked) {
      const tagId = Number(id);
      const selected = new Set(this.tagFilters);
      if (checked) {
        selected.add(tagId);
      } else {
        selected.delete(tagId);
      }
      this.tagFilters = [...selected];
      this.publishState();
      this.scheduleSaveUiState();
    },

    applyMediaMute() {
      document.querySelectorAll("video, audio").forEach((element) => {
        element.muted = this.muted;
      });
    },

    openSettings() {
      if (window.__anyfileDesktop) {
        this.settingsRequest = {
          nonce: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
        };
        this.publishState();
        return;
      }
      this.settingsOpen = true;
      this.settingsError = "";
      this.loadRoots();
      document.body.classList.add("no-scroll");
    },

    closeSettings() {
      this.settingsOpen = false;
      if (!this.current) document.body.classList.remove("no-scroll");
    },

    async loadRoots() {
      try {
        const response = await fetch("/api/roots", { headers: { Accept: "application/json" } });
        const data = await response.json();
        this.roots = Array.isArray(data.roots) ? data.roots : [];
      } catch {
        /* 忽略，主列表仍可显示 */
      }
    },

    async addRoot() {
      const path = this.newRoot.trim();
      if (!path || this.settingsBusy) return;
      this.settingsBusy = true;
      this.settingsError = "";
      try {
        const response = await fetch("/api/roots", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path }),
        });
        const data = await response.json();
        if (!response.ok || !data.ok) {
          this.settingsError = data.error || "添加失败";
          return;
        }
        this.roots = data.roots || [];
        this.newRoot = "";
        await this.load(true);
        this.showToast("已添加资源目录");
      } catch (err) {
        this.settingsError = `添加失败：${err.message}`;
      } finally {
        this.settingsBusy = false;
      }
    },

    async removeRoot(root) {
      if (this.settingsBusy) return;
      this.settingsBusy = true;
      this.settingsError = "";
      try {
        const response = await fetch(`/api/roots/${root.id}`, { method: "DELETE" });
        const data = await response.json();
        if (!response.ok || !data.ok) {
          this.settingsError = data.error || "移除失败";
          return;
        }
        this.roots = data.roots || [];
        await this.load(true);
        this.showToast(`已移除 ${root.name}`);
      } catch (err) {
        this.settingsError = `移除失败：${err.message}`;
      } finally {
        this.settingsBusy = false;
      }
    },

    onWheel(event) {
      if (!event.ctrlKey) return;
      if (this.viewMode !== "grid" || this.settingsOpen || this.current) return;
      const target = event.target;
      if (target && target.closest && target.closest("input, textarea, select, [contenteditable='true']")) {
        return;
      }
      event.preventDefault();
      const step = event.deltaY > 0 ? -20 : 20;
      this.density = Math.min(560, Math.max(180, this.density + step));
    },

    goPage(value) {
      this.page = Math.min(this.pageCount, Math.max(1, value));
      const area = document.querySelector(".content");
      if (area) area.scrollTo({ top: 0, behavior: "auto" });
    },

    setPageSize(size) {
      this.pageSize = size;
      this.page = 1;
      this.closePageMenu(true);
    },

    matchesCategory(item) {
      return this.matchesCategoryMode(item, this.mode);
    },

    categoryIsUnder(category, groupKey) {
      let current = category;
      const seen = new Set();
      while (current) {
        if (current.key === groupKey) return true;
        if (!current.parentKey || seen.has(current.key)) return false;
        seen.add(current.key);
        current = this.customCategories.find(
          (entry) => entry.key === current.parentKey
        );
      }
      return false;
    },

    matchesCategoryMode(item, mode) {
      if (this.ignoreApplied && this.isClassified(item)) {
        return false;
      }
      if (mode === "favorites") {
        return !!item.favorite;
      }
      if (mode.startsWith("tag:")) {
        const tagId = Number(mode.slice(4));
        return (item.tag_ids || []).includes(tagId);
      }
      if (mode.startsWith("custom_group:")) {
        const groupId = Number(mode.slice("custom_group:".length));
        const group = this.customCategories.find(
          (entry) => entry.id === groupId && entry.isGroup
        );
        if (!group) return false;
        return this.customCategories.some((category) => {
          if (!this.categoryIsUnder(category, group.key)) return false;
          return (
            (category.extensions.length && category.extensions.includes(item.ext)) ||
            category.fileIds.includes(item.id)
          );
        });
      }
      if (mode.startsWith("custom:")) {
        const category = this.customCategories.find((entry) => entry.key === mode);
        if (!category) return false;
        return (
          (category.extensions.length && category.extensions.includes(item.ext)) ||
          category.fileIds.includes(item.id)
        );
      }
      if (mode === "all") {
        return !(this.ignoreClassified && this.isClassified(item));
      }
      return kindBucket(item.kind) === mode;
    },

    isClassified(item) {
      if ((item.category_ids || []).length) return true;
      return this.customCategories.some((category) => {
        if (category.isGroup) return false;
        return (
          (category.extensions.length && category.extensions.includes(item.ext)) ||
          category.fileIds.includes(item.id)
        );
      });
    },

    matchesQuery(item) {
      const keyword = this.query.trim().toLowerCase();
      if (!keyword) return true;
      const haystack = `${item.name} ${item.folder} ${item.kind_label} ${item.ext}`.toLowerCase();
      if (haystack.includes(keyword)) return true;
      const compact = keyword.replace(/\s+/g, "");
      if (!compact) return true;
      return (
        (item.pinyin || "").includes(compact) ||
        (item.pinyin_abbr || "").includes(compact)
      );
    },

    pageLabel(option) {
      return option === "all" ? "所有" : String(option);
    },

    setViewMode(mode) {
      const next = mode === "list" ? "list" : "grid";
      if (next === this.viewMode) return;
      this.viewMode = next;
      const area = document.querySelector(".content");
      if (area) area.scrollTop = 0;
      this.publishState();
      this.scheduleSaveUiState();
    },

    toggleSortMenu() {
      if (this.sortOpen) {
        this.closeSortMenu(true);
        return;
      }
      this.positionSortMenu();
      this.groupOpen = false;
      this.sortOpen = true;
      this.$nextTick(() => this.focusMenuItems("sortMenu"));
    },

    closeSortMenu(restoreFocus = false) {
      this.sortOpen = false;
      if (restoreFocus) {
        this.$refs.sortBox?.querySelector(".sort-trigger")?.focus();
      }
    },

    closeGroupMenu(restoreFocus = false) {
      this.groupOpen = false;
      if (restoreFocus) {
        this.$refs.groupBox?.querySelector(".sort-trigger")?.focus();
      }
    },

    focusMenuItems(menuId) {
      const first = document.querySelector(`#${menuId} button`);
      first?.focus();
    },

    navigateMenu(event, kind) {
      const menu = event.currentTarget;
      const buttons = [...menu.querySelectorAll("button")];
      if (!buttons.length) return;
      const index = buttons.indexOf(document.activeElement);
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (kind === "sort") this.closeSortMenu(true);
        else if (kind === "group") this.closeGroupMenu(true);
        else this.closePageMenu(true);
        return;
      }
      if (event.key === "Tab") {
        if (kind === "sort") this.closeSortMenu(false);
        else if (kind === "group") this.closeGroupMenu(false);
        else this.closePageMenu(false);
        return;
      }
      let next = -1;
      if (event.key === "ArrowDown") next = index < 0 ? 0 : (index + 1) % buttons.length;
      else if (event.key === "ArrowUp") next = index < 0 ? buttons.length - 1 : (index - 1 + buttons.length) % buttons.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = buttons.length - 1;
      if (next < 0) return;
      event.preventDefault();
      buttons[next].focus();
    },

    onSortMenuKeydown(event) {
      this.navigateMenu(event, "sort");
    },

    onGroupMenuKeydown(event) {
      this.navigateMenu(event, "group");
    },

    togglePageMenu() {
      if (this.pageMenuOpen) {
        this.closePageMenu(true);
        return;
      }
      this.pageMenuOpen = true;
      this.$nextTick(() => this.focusMenuItems("pageSizeMenu"));
    },

    closePageMenu(restoreFocus = false) {
      this.pageMenuOpen = false;
      if (restoreFocus) {
        this.$refs.pageBox?.querySelector(".page-select-trigger")?.focus();
      }
    },

    onPageMenuKeydown(event) {
      this.navigateMenu(event, "page");
    },

    positionSortMenu() {
      const box = this.$refs.sortBox;
      if (!box) return;
      const rect = box.getBoundingClientRect();
      this.sortMenuStyle = {
        top: `${Math.round(rect.bottom + 6)}px`,
        right: `${Math.max(8, Math.round(window.innerWidth - rect.right))}px`,
      };
    },

    toggleGroupMenu() {
      if (this.groupOpen) {
        this.closeGroupMenu(true);
        return;
      }
      this.positionGroupMenu();
      this.sortOpen = false;
      this.groupOpen = true;
      this.$nextTick(() => this.focusMenuItems("groupMenu"));
    },

    positionGroupMenu() {
      const box = this.$refs.groupBox;
      if (!box) return;
      const rect = box.getBoundingClientRect();
      this.groupMenuStyle = {
        top: `${Math.round(rect.bottom + 6)}px`,
        right: `${Math.max(8, Math.round(window.innerWidth - rect.right))}px`,
      };
    },

    chooseSort(value) {
      this.sort = value;
      this.closeSortMenu(true);
    },

    chooseGroup(value) {
      if (!["none", "name", "time", "root"].includes(value)) return;
      this.groupBy = value;
      this.closeGroupMenu(true);
      this.page = 1;
      this.scheduleSaveUiState();
    },

    updateToolbarOverflow() {
      const el = this.$refs.toolbar;
      if (!el) return;
      const overflow = el.scrollWidth > el.clientWidth + 2;
      this.toolbarOverflow = overflow;
      if (!overflow && el.scrollLeft !== 0) el.scrollLeft = 0;
      if (this.sortOpen) this.positionSortMenu();
      if (this.groupOpen) this.positionGroupMenu();
      this.$nextTick(this.updateToolbarArrows);
    },

    onToolbarScroll() {
      this.closeSortMenu(false);
      this.closeGroupMenu(false);
      this.updateToolbarArrows();
    },

    updateToolbarArrows() {
      const el = this.$refs.toolbar;
      if (!el) {
        this.toolbarCanLeft = false;
        this.toolbarCanRight = false;
        return;
      }
      this.toolbarCanLeft = el.scrollLeft > 2;
      this.toolbarCanRight = el.scrollLeft + el.clientWidth < el.scrollWidth - 2;
    },

    scrollToolbar(direction) {
      const el = this.$refs.toolbar;
      if (!el) return;
      const distance = Math.max(180, Math.round(el.clientWidth * 0.65));
      el.scrollBy({ left: direction * distance, behavior: "smooth" });
      window.setTimeout(this.updateToolbarArrows, 220);
    },

    groupInfo(item) {
      if (this.groupBy === "root") {
        const rootPath = String(item.root || "");
        const index = this.roots.findIndex((root) => root.path === rootPath);
        return {
          key: rootPath || "unknown",
          label: item.root_name || this.roots[index]?.name || rootPath || "未知目录",
          order: index >= 0 ? index : 999,
        };
      }
      if (this.groupBy === "time") {
        const now = Date.now() / 1000;
        const age = Math.max(0, now - (Number(item.mtime) || 0));
        if (age <= 86400) return { key: "24h", label: "24 小时内", order: 0 };
        if (age <= 3 * 86400) return { key: "3d", label: "3 天内", order: 1 };
        if (age <= 7 * 86400) return { key: "7d", label: "7 天内", order: 2 };
        if (age <= 30 * 86400) return { key: "30d", label: "30 天内", order: 3 };
        return { key: "older", label: "更早", order: 4 };
      }
      const pinyin = String(item.pinyin || "").trim();
      const base = pinyin || String(item.name || "");
      const first = base.charAt(0).toUpperCase();
      const label = /^[A-Z]$/.test(first) ? first : "#";
      return {
        key: label,
        label,
        order: label === "#" ? 999 : label.charCodeAt(0),
      };
    },

    onDocumentPointerDown(event) {
      const target = event.target instanceof Element ? event.target : null;
      if (!target) return;
      if (
        this.sortOpen &&
        !this.$refs.sortBox?.contains(target) &&
        !target.closest("#sortMenu")
      ) {
        this.closeSortMenu(false);
      }
      if (
        this.groupOpen &&
        !this.$refs.groupBox?.contains(target) &&
        !target.closest("#groupMenu")
      ) {
        this.closeGroupMenu(false);
      }
      if (
        this.pageMenuOpen &&
        !this.$refs.pageBox?.contains(target) &&
        !target.closest("#pageSizeMenu")
      ) {
        this.closePageMenu(false);
      }
      if (
        this.moreOpen &&
        !this.$refs.moreBox?.contains(target) &&
        !target.closest("#topMoreMenu")
      ) {
        this.closeMoreMenu(false);
      }
    },

    onDocumentClick(event) {
      if (this.tourOpen && Date.now() - (this._tourOpenedAt || 0) > 150) {
        const card = this.$refs.tourCard;
        const target = this.tourStep
          ? document.querySelector(this.tourStep.selector)
          : null;
        if (
          !card?.contains(event.target) &&
          !target?.contains(event.target)
        ) {
          this.closeTour();
        }
      }
      if (this.sortOpen && !this.$refs.sortBox?.contains(event.target)) {
        this.sortOpen = false;
      }
      if (this.groupOpen && !this.$refs.groupBox?.contains(event.target)) {
        this.groupOpen = false;
      }
      if (this.pageMenuOpen && !this.$refs.pageBox?.contains(event.target)) {
        this.closePageMenu(false);
      }
      if (this.moreOpen && !this.$refs.moreBox?.contains(event.target)) {
        this.closeMoreMenu(false);
      }
    },

    toggleMoreMenu() {
      if (this.moreOpen) {
        this.closeMoreMenu(true);
        return;
      }
      this.moreOpen = true;
      this.$nextTick(() => {
        const first = this.$refs.moreMenu?.querySelector("button:not(:disabled)");
        first?.focus();
      });
    },

    closeMoreMenu(restoreFocus = false) {
      this.moreOpen = false;
      if (restoreFocus) {
        this.$refs.moreButton?.focus();
      }
    },

    refreshFromMore() {
      if (this.loading) return;
      this.closeMoreMenu(false);
      this.load(true);
    },

    toggleViewFromMore() {
      this.closeMoreMenu(false);
      this.setViewMode(this.viewMode === "grid" ? "list" : "grid");
    },

    openSettingsFromMore() {
      this.closeMoreMenu(false);
      this.openSettings();
    },

    startTour() {
      this.closeTour();
      this._tourPreviousFocus = document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
      this._tourFocusPending = true;
      this.moreOpen = false;
      this.sortOpen = false;
      this.groupOpen = false;
      this.settingsOpen = false;
      if (this.current) this.close();
      this.tourOpen = true;
      this._tourOpenedAt = Date.now();
      this.tourIndex = 0;
      this.tourStep = null;
      this.tourReady = false;
      this.tourSpotStyle = { display: "none" };
      this.bindTourListeners();
      this.$nextTick(this.focusTourStep);
    },

    closeTour() {
      const wasOpen = this.tourOpen;
      if (this._tourTimer) {
        clearTimeout(this._tourTimer);
        this._tourTimer = null;
      }
      if (this._tourFrame) {
        cancelAnimationFrame(this._tourFrame);
        this._tourFrame = null;
      }
      if (this._tourResizeHandler) {
        window.removeEventListener("resize", this._tourResizeHandler);
      }
      this._tourResizeHandler = null;
      if (this._tourScrollArea && this._tourScrollHandler) {
        this._tourScrollArea.removeEventListener("scroll", this._tourScrollHandler);
      }
      this._tourScrollArea = null;
      this._tourScrollHandler = null;
      this.tourOpen = false;
      this.tourReady = false;
      this.tourStep = null;
      this.tourSpotStyle = { display: "none" };
      if (wasOpen) {
        const previous = this._tourPreviousFocus;
        this._tourPreviousFocus = null;
        if (previous && previous.isConnected) {
          previous.focus({ preventScroll: true });
        }
      }
      this._tourFocusPending = false;
    },

    bindTourListeners() {
      this._tourScrollArea = document.querySelector(".content");
      this._tourScrollHandler = () => this.scheduleTourPosition();
      if (this._tourScrollArea) {
        this._tourScrollArea.addEventListener("scroll", this._tourScrollHandler, { passive: true });
      }
      this._tourResizeHandler = () => this.scheduleTourPosition();
      window.addEventListener("resize", this._tourResizeHandler);
    },

    focusTourStep() {
      if (!this.tourOpen) return;
      const steps = this.tourSteps;
      if (!steps.length) {
        this.closeTour();
        return;
      }
      let index = this.tourIndex;
      const usable = (step) => {
        if (step.centered) return true;
        const element = document.querySelector(step.selector);
        if (!element) return false;
        const rect = element.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      };
      while (index < steps.length && !usable(steps[index])) {
        index += 1;
      }
      if (index >= steps.length) {
        this.closeTour();
        return;
      }
      this.tourIndex = index;
      this.tourReady = false;
      this._tourFocusPending = true;
      const step = steps[index];
      if (step.centered) {
        this._tourFocusPending = true;
        this.measureTourStep(step);
        return;
      }
      const target = document.querySelector(step.selector);
      if (!target) {
        this.tourIndex += 1;
        this.$nextTick(this.focusTourStep);
        return;
      }
      target.scrollIntoView({ block: "nearest", inline: "center", behavior: "auto" });
      if (this._tourTimer) clearTimeout(this._tourTimer);
      this._tourTimer = setTimeout(() => this.measureTourStep(step), 40);
    },

    scheduleTourPosition() {
      if (!this.tourOpen || !this.tourStep) return;
      if (this._tourFrame) cancelAnimationFrame(this._tourFrame);
      this._tourFrame = requestAnimationFrame(() => {
        this._tourFrame = null;
        if (this.tourOpen && this.tourStep) this.measureTourStep(this.tourStep);
      });
    },

    measureTourStep(step) {
      if (!this.tourOpen) return;
      if (step.centered) {
        this.tourSpotStyle = { display: "none" };
        this.tourStep = step;
        this.tourReady = false;
        this.$nextTick(() => {
          const card = this.$refs.tourCard;
          const cardWidth = card ? card.offsetWidth : 340;
          const cardHeight = card ? card.offsetHeight : 190;
          const margin = 12;
          const maxLeft = Math.max(margin, window.innerWidth - cardWidth - margin);
          const maxTop = Math.max(margin, window.innerHeight - cardHeight - margin);
          const left = Math.min(maxLeft, Math.max(margin, (window.innerWidth - cardWidth) / 2));
          const top = Math.min(maxTop, Math.max(margin, (window.innerHeight - cardHeight) / 2));
          this.tourCardStyle = {
            left: `${Math.round(left)}px`,
            top: `${Math.round(top)}px`,
          };
          this.$nextTick(() => {
            this.tourReady = true;
            if (this._tourFocusPending) {
              this._tourFocusPending = false;
              this.$nextTick(() => {
                this.$refs.tourCard?.focus({ preventScroll: true });
              });
            }
          });
        });
        return;
      }
      const target = document.querySelector(step.selector);
      if (!target) return;
      const rect = target.getBoundingClientRect();
      if (rect.width < 1 || rect.height < 1) return;
      const pad = 6;
      const left = Math.max(0, Math.round(rect.left - pad));
      const top = Math.max(0, Math.round(rect.top - pad));
      const right = Math.min(window.innerWidth, Math.round(rect.right + pad));
      const bottom = Math.min(window.innerHeight, Math.round(rect.bottom + pad));
      const spot = {
        left,
        top,
        width: Math.max(1, right - left),
        height: Math.max(1, bottom - top),
      };
      this.tourSpotStyle = {
        display: "block",
        left: `${spot.left}px`,
        top: `${spot.top}px`,
        width: `${spot.width}px`,
        height: `${spot.height}px`,
      };
      this.tourStep = step;
      this.tourReady = false;
      this.$nextTick(() => {
        const card = this.$refs.tourCard;
        const cardWidth = card ? card.offsetWidth : 340;
        const cardHeight = card ? card.offsetHeight : 190;
        const margin = 12;
        const maxLeft = Math.max(margin, window.innerWidth - cardWidth - margin);
        const maxTop = Math.max(margin, window.innerHeight - cardHeight - margin);
        let left = rect.left + rect.width / 2 - cardWidth / 2;
        let top = rect.bottom + 10;
        if (top + cardHeight > window.innerHeight - margin) {
          top = rect.top - cardHeight - 10;
        }
        if (top < margin) {
          top = Math.min(maxTop, Math.max(margin, rect.bottom + 10));
        }
        left = Math.min(maxLeft, Math.max(margin, left));
        top = Math.min(maxTop, Math.max(margin, top));
        this.tourCardStyle = { left: `${Math.round(left)}px`, top: `${Math.round(top)}px` };
        this.$nextTick(() => {
          this.tourReady = true;
          if (this._tourFocusPending) {
            this._tourFocusPending = false;
            this.$nextTick(() => {
              this.$refs.tourCard?.focus({ preventScroll: true });
            });
          }
        });
      });
    },

    nextTourStep() {
      if (this.tourIndex + 1 >= this.tourSteps.length) {
        this.closeTour();
        return;
      }
      this.tourIndex += 1;
      this.tourReady = false;
      this.$nextTick(this.focusTourStep);
    },

    prevTourStep() {
      if (this.tourIndex <= 0) return;
      this.tourIndex -= 1;
      this.tourReady = false;
      this.$nextTick(this.focusTourStep);
    },

    onKeydown(event) {
      if (this.tourOpen && event.key === "Escape") {
        event.preventDefault();
        this.closeTour();
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "a" && !this.current && !this.settingsOpen) {
        const active = document.activeElement;
        const inField =
          /^(input|textarea|select)$/i.test(active?.tagName || "") || active?.isContentEditable;
        if (!inField) {
          event.preventDefault();
          this.selectAll();
          return;
        }
      }
      if (event.key === "Escape") {
        if (this.moreOpen) {
          this.closeMoreMenu(true);
          return;
        }
        if (this.pageMenuOpen) {
          this.closePageMenu(true);
          return;
        }
        if (this.sortOpen) {
          this.closeSortMenu(true);
          return;
        }
        if (this.groupOpen) {
          this.closeGroupMenu(true);
          return;
        }
        if (this.settingsOpen) {
          this.closeSettings();
          return;
        }
        if (this.current) {
          this.close();
          return;
        }
      }
      if (!this.current) {
        if (event.key === "/" && !/input|textarea|select/i.test(document.activeElement?.tagName || "")) {
          event.preventDefault();
          document.querySelector(".search input")?.focus();
        }
        return;
      }
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        this.step(-1);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        this.step(1);
      }
    },

    async openWithSystem() {
      return this.openExternal(true);
    },

    async openWithConfigured() {
      return this.openExternal(false);
    },

    async openExternal(forceSystem) {
      if (!this.current) return;
      try {
        const response = await fetch(
          `/api/open/${this.current.id}${forceSystem ? "?system=1" : ""}`,
          { method: "POST" }
        );
        const data = await response.json();
        const suffix = data.custom ? "（分类默认程序）" : "（系统默认程序）";
        this.showToast(data.ok ? `已用程序打开${suffix}` : "打开失败，请检查默认程序");
      } catch {
        this.showToast("打开失败，服务可能已停止");
      }
    },

    async reveal() {
      if (!this.current) return;
      try {
        const response = await fetch(`/api/reveal/${this.current.id}`, { method: "POST" });
        const data = await response.json();
        this.showToast(data.ok ? "已打开文件夹" : "无法打开所在文件夹");
      } catch {
        this.showToast("操作失败，服务可能已停止");
      }
    },

    async openFolder() {
      try {
        const response = await fetch("/api/open-folder", { method: "POST" });
        const data = await response.json();
        this.showToast(data.ok ? "已打开资源文件夹" : "无法打开资源文件夹");
      } catch {
        this.showToast("操作失败，服务可能已停止");
      }
    },

    async toggleFavorite(item) {
      if (!item || !item.id) return;
      const targetFavorite = !item.favorite;
      try {
        const response = await fetch(`/api/file/${item.id}/favorite`, {
          method: "PUT",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ favorite: targetFavorite }),
        });
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.error || "favorite failed");
        this.applyFavorite(item.id, !!data.favorite);
        this.showToast(
          data.favorite ? "\u5df2\u6536\u85cf" : "\u5df2\u53d6\u6d88\u6536\u85cf"
        );
      } catch {
        this.showToast("\u6536\u85cf\u64cd\u4f5c\u5931\u8d25");
      }
    },

    applyFavorite(fileId, favorite) {
      for (const entry of this.items) {
        if (entry.id === fileId) entry.favorite = favorite;
      }
      if (this.selected?.id === fileId) this.selected.favorite = favorite;
      if (this.current?.id === fileId) this.current.favorite = favorite;
      if (this.mode === "favorites" && !favorite) {
        this.selectedIds = this.selectedIds.filter((id) => id !== fileId);
        if (this.selected?.id === fileId) {
          this.selected =
            this.selectedIds.length === 1
              ? this.items.find((entry) => entry.id === this.selectedIds[0]) || null
              : null;
        }
      }
      this.publishState();
    },

    async copyPath() {
      const text = this.current?.path || this.library.root || "";
      if (!text) return;
      try {
        await navigator.clipboard.writeText(text);
        this.showToast("已复制路径");
      } catch {
        const helper = document.createElement("textarea");
        helper.value = text;
        helper.setAttribute("readonly", "");
        helper.style.position = "fixed";
        helper.style.opacity = "0";
        document.body.appendChild(helper);
        helper.select();
        const copied = document.execCommand("copy");
        document.body.removeChild(helper);
        this.showToast(copied ? "已复制路径" : "复制失败，请手动选择路径");
      }
    },

    showToast(message) {
      this.toast = message;
      clearTimeout(this.toastTimer);
      this.toastTimer = setTimeout(() => {
        this.toast = "";
      }, 1800);
    },

    publishState() {
      const current = this.selected || this.current;
      const selected = current
        ? {
            id: current.id,
            name: current.name,
            kind: current.kind,
            kind_label: current.kind_label,
            size: current.size,
            mtime_text: current.mtime_text,
            ctime_text: current.ctime_text,
            folder: current.folder,
            path: current.path,
            thumb: current.thumb,
            duration: current.duration,
            width: current.width,
            height: current.height,
            favorite: !!current.favorite,
            tag_ids: current.tag_ids || [],
            note: current.note || "",
            preview: current.preview || "",
            tags: (current.tag_ids || [])
              .map((id) => this.tags.find((tag) => tag.id === id))
              .filter(Boolean)
              .map((tag) => ({ id: tag.id, name: tag.name })),
          }
        : null;

      window.anyfileState = {
        ready: !this.loading,
        mode: this.mode,
        counts: { ...this.counts },
        total: this.displayTotal,
        totalSizeText: this.displayTotalSizeText,
        root: this.roots[0]?.path || this.library.root,
        muted: this.muted,
        viewMode: this.viewMode,
        revision: this.contentRevision,
        categoryRevision: this.categoryRevision,
        tagRevision: this.tagRevision,
        spaceId: this.activeSpaceId,
        spaceName: this.activeSpaceName,
        rememberPlayback: this.rememberPlayback,
        ignoreClassified: this.ignoreClassified,
        tagFilters: this.tagFilters,
        roots: this.roots.map((root) => ({ id: root.id, path: root.path, name: root.name, exists: root.exists })),
        selected,
        selectedIds: this.selectedIds,
        selectedCount: this.selectedIds.length,
        selectedCategoryIdsAll: (() => {
          const selectedItems = this.items.filter((item) => this.selectedIds.includes(item.id));
          if (!selectedItems.length) return [];
          return (selectedItems[0].category_ids || []).filter((id) =>
            selectedItems.every((item) => (item.category_ids || []).includes(id))
          );
        })(),
        selectedTagIdsAll: (() => {
          const selectedItems = this.items.filter((item) => this.selectedIds.includes(item.id));
          if (!selectedItems.length) return [];
          return (selectedItems[0].tag_ids || []).filter((id) =>
            selectedItems.every((item) => (item.tag_ids || []).includes(id))
          );
        })(),
        selectedFavoriteAll: (() => {
          const selectedItems = this.items.filter((item) => this.selectedIds.includes(item.id));
          return selectedItems.length > 0 && selectedItems.every((item) => !!item.favorite);
        })(),
        playRequest: this.playRequest,
        settingsRequest: this.settingsRequest,
        error: this.error,
      };
    },

    kindColor(kind) {
      const palette = this.theme === "light" ? KIND_COLORS_LIGHT : KIND_COLORS;
      return palette[kind] || palette.other;
    },

    fmtSize,
    fmtDuration,
    timeOnly,

    folderLabel(folder) {
      return !folder || folder === "." ? "根目录" : folder;
    },

    displayFolder(item) {
      if (!item) return "";
      const folder = !item.folder || item.folder === "." ? "" : item.folder;
      if (this.roots.length > 1) {
        return folder ? `${item.root_name} / ${folder}` : item.root_name;
      }
      return folder || "根目录";
    },
  },
});
app.directive("lazy-src", lazySrcDirective);
app.mount("#app");
