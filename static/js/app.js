/* AnyFile 前端：Vue 3（全局构建，无需打包步骤） */

const { createApp } = Vue;

const collator = new Intl.Collator("zh-Hans-CN", { numeric: true, sensitivity: "base" });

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

createApp({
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
      ],
      moreOpen: false,
      doubleClickDefault: false,
      rememberPlayback: true,
      rememberView: true,
      savedPage: 1,
      savedScrollY: 0,
      sortOptions: [
        { value: "name", label: "名称" },
        { value: "mtime", label: "修改时间" },
        { value: "size", label: "文件大小" },
        { value: "duration", label: "时长" },
      ],
      mode: "all",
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
      textRequestId: 0,
      toast: "",
      toastTimer: null,
      tabs: TABS,
      skeletons: Array.from({ length: 12 }, (_, index) => index),
    };
  },

  computed: {
    quickViewTabs() {
      const tabs = this.quickViews.map((mode) => ({
        mode,
        label: this.modeLabel(mode) || mode,
        count: this.counts[mode] || 0,
      }));
      // 从左侧分类树/标签进入、但不在快速查看里的分类，也临时显示为激活项
      const hiddenBasic = this.basicCategories.some(
        (category) => category.key === this.mode && category.hidden
      );
      if (this.mode !== "all" && !hiddenBasic && !tabs.some((tab) => tab.mode === this.mode)) {
        const label = this.modeLabel(this.mode);
        if (label) {
          tabs.push({
            mode: this.mode,
            label,
            count: this.counts[this.mode] || 0,
          });
        }
      }
      return tabs;
    },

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

    counts() {
      const result = { all: this.items.length };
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
        const key = item.category && result[item.category] !== undefined
          ? item.category
          : kindBucket(item.kind);
        result[key] = (result[key] || 0) + 1;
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
      if (this.scanFound > 0) {
        return `正在扫描，已发现 ${this.scanFound} 个文件`;
      }
      if (this.loadingElapsed >= 5) {
        return "文件较多，正在并行扫描，请稍候…";
      }
      return "正在扫描资源目录…";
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

    playerIndex() {
      if (!this.current) return -1;
      return this.pagedVisible.findIndex((item) => item.id === this.current.id);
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
      this._scrollArea.addEventListener("scroll", this.scheduleSaveUiState, { passive: true });
    }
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
      toast: (message) => this.showToast(String(message || "")),
      close: () => this.close(),
      setMuted: (value) => this.setMuted(value),
      setTheme: (theme) => this.setTheme(theme),
      selectOnly: (id) => {
        const item = this.items.find((entry) => entry.id === id);
        if (item) this.select(item);
      },
      toggleTag: (id, checked) => this.toggleTag(id, checked),
      setNote: (id, note) => this.setNote(id, note),
      reloadSpace: async (spaceId = "", spaceName = "") => {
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
    window.removeEventListener("keydown", this.onKeydown);
    window.removeEventListener("wheel", this.onWheel);
    window.removeEventListener("pagehide", this.flushUiState);
    window.removeEventListener("resize", this.updateToolbarOverflow);
    if (this._toolbarObserver) {
      this._toolbarObserver.disconnect();
      this._toolbarObserver = null;
    }
    if (this._scrollArea) {
      this._scrollArea.removeEventListener("scroll", this.scheduleSaveUiState);
      this._scrollArea = null;
    }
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
        if (["none", "name", "time"].includes(state.groupBy)) {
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
      if (item.kind === "image" && item.preview) {
        // 单击选中时预热预览图，双击进入查看器时可直接用缩放后的缓存
        fetch(item.preview, { cache: "no-store" }).catch(() => {});
      }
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

    toggleMute() {
      this.muted = !this.muted;
    },

    setMuted(value) {
      this.muted = !!value;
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
      this.pageMenuOpen = false;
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
        return true;
      }
      return kindBucket(item.kind) === mode;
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
        this.sortOpen = false;
        return;
      }
      this.positionSortMenu();
      this.groupOpen = false;
      this.sortOpen = true;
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
        this.groupOpen = false;
        return;
      }
      this.positionGroupMenu();
      this.sortOpen = false;
      this.groupOpen = true;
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
      this.sortOpen = false;
    },

    chooseGroup(value) {
      if (!["none", "name", "time"].includes(value)) return;
      this.groupBy = value;
      this.groupOpen = false;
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
      this.sortOpen = false;
      this.groupOpen = false;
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

    onDocumentClick(event) {
      if (this.sortOpen && !this.$refs.sortBox?.contains(event.target)) {
        this.sortOpen = false;
      }
      if (this.groupOpen && !this.$refs.groupBox?.contains(event.target)) {
        this.groupOpen = false;
      }
      if (this.pageMenuOpen && !this.$refs.pageBox?.contains(event.target)) {
        this.pageMenuOpen = false;
      }
      if (this.moreOpen && !this.$refs.moreBox?.contains(event.target)) {
        this.moreOpen = false;
      }
    },

    onKeydown(event) {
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
        if (this.pageMenuOpen) {
          this.pageMenuOpen = false;
          return;
        }
        if (this.sortOpen) {
          this.sortOpen = false;
          return;
        }
        if (this.groupOpen) {
          this.groupOpen = false;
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
        this.showToast(data.ok ? "已在资源管理器中显示" : "无法打开所在文件夹");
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
        total: this.items.length,
        totalSizeText: this.totalSizeText,
        root: this.roots[0]?.path || this.library.root,
        muted: this.muted,
        viewMode: this.viewMode,
        revision: this.contentRevision,
        categoryRevision: this.categoryRevision,
        tagRevision: this.tagRevision,
        spaceId: this.activeSpaceId,
        spaceName: this.activeSpaceName,
        rememberPlayback: this.rememberPlayback,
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
        playRequest: this.playRequest,
        settingsRequest: this.settingsRequest,
        error: this.error,
      };
    },

    kindColor(kind) {
      return KIND_COLORS[kind] || KIND_COLORS.other;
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
}).mount("#app");
