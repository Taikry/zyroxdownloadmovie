/**
 * Hongguo Duanju Batch Downloader - Frontend Controller
 * Platform: https://hongguoduanju.com/
 */

// Application State
const state = {
  currentCategory: 'all',
  activeDrama: null,
  selectedEpisodes: new Set(),
  socket: null,
  isPaused: false,
  downloadStatus: null,
};

// DOM References
const elements = {
  sectionsWrapper: document.getElementById('sectionsWrapper'),
  pageSkeleton: document.getElementById('pageSkeleton'),
  searchInput: document.getElementById('searchInput'),
  searchActionBtn: document.getElementById('searchActionBtn'),
  searchClearBtn: document.getElementById('searchClearBtn'),
  searchResultsSection: document.getElementById('searchResultsSection'),
  searchGrid: document.getElementById('searchGrid'),
  searchQueryLabel: document.getElementById('searchQueryLabel'),
  searchResultCount: document.getElementById('searchResultCount'),

  // Drama Modal
  dramaModal: document.getElementById('dramaModal'),
  modalCover: document.getElementById('modalCover'),
  modalBadge: document.getElementById('modalBadge'),
  modalPlatformBadge: document.getElementById('modalPlatformBadge'),
  modalTitle: document.getElementById('modalTitle'),
  modalEpCountBadge: document.getElementById('modalEpCountBadge'),
  modalTags: document.getElementById('modalTags'),
  modalIntro: document.getElementById('modalIntro'),
  modalEpisodeGrid: document.getElementById('modalEpisodeGrid'),
  episodeSelectedStat: document.getElementById('episodeSelectedStat'),
  btnDownloadAll: document.getElementById('btnDownloadAll'),
  btnDownloadAllSub: document.getElementById('btnDownloadAllSub'),
  btnDownloadSelected: document.getElementById('btnDownloadSelected'),
  selectedCountText: document.getElementById('selectedCountText'),
  workerSelect: document.getElementById('workerSelect'),

  // Drawer
  downloadDrawer: document.getElementById('downloadDrawer'),
  toggleDrawerBtn: document.getElementById('toggleDrawerBtn'),
  activeCountBadge: document.getElementById('activeCountBadge'),
  drawerOverallSpeed: document.getElementById('drawerOverallSpeed'),
  drawerOverallPercent: document.getElementById('drawerOverallPercent'),
  drawerOverallProgressBar: document.getElementById('drawerOverallProgressBar'),
  drawerCountTotal: document.getElementById('drawerCountTotal'),
  drawerCountCompleted: document.getElementById('drawerCountCompleted'),
  drawerCountActive: document.getElementById('drawerCountActive'),
  drawerCountQueued: document.getElementById('drawerCountQueued'),
  drawerTaskList: document.getElementById('drawerTaskList'),
  btnPauseResume: document.getElementById('btnPauseResume'),
  pauseIcon: document.getElementById('pauseIcon'),
  pauseLabel: document.getElementById('pauseLabel'),
  drawerFolderPath: document.getElementById('drawerFolderPath'),

  // Folder & Token Settings
  openFolderModalBtn: document.getElementById('openFolderModalBtn'),
  navFolderLabel: document.getElementById('navFolderLabel'),
  folderModal: document.getElementById('folderModal'),
  folderInput: document.getElementById('folderInput'),
  btnBrowseWindowsFolder: document.getElementById('btnBrowseWindowsFolder'),
  btnApplyFolder: document.getElementById('btnApplyFolder'),
  modalFolderDisplay: document.getElementById('modalFolderDisplay'),
  dramaboxTokenInput: document.getElementById('dramaboxTokenInput'),
  btnSaveDramaboxToken: document.getElementById('btnSaveDramaboxToken'),
  dramaboxTokenStatus: document.getElementById('dramaboxTokenStatus'),

  // Player Modal
  playerModal: document.getElementById('playerModal'),
  playerTitle: document.getElementById('playerTitle'),
  videoPlayer: document.getElementById('videoPlayer'),

  // Toast Container
  toastContainer: document.getElementById('toastContainer'),
};

// ─── Initialization ────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }

  initThemeSystem();
  setupEventListeners();
  initTypewriterEffect();
  connectWebSocket();
  loadSystemConfig();
  loadHomepageSections();
  checkCookieStatus();
  checkLicenseStatus();
  setTimeout(() => checkAppUpdate(false), 1800);

  // Auto open VIP License & ABA KHQR modal if URL has #license, #aba, or ?vip=1
  if (window.location.hash === '#license' || window.location.hash === '#aba' || window.location.search.includes('license=1') || window.location.search.includes('vip=1')) {
    setTimeout(() => openLicenseModal('aba'), 300);
  }
  window.addEventListener('hashchange', () => {
    if (window.location.hash === '#license' || window.location.hash === '#aba') {
      openLicenseModal('aba');
    }
  });
});

// ─── Dynamic Typing Text Animation ──────────────────────────────────────────
function initTypewriterEffect() {
  const el = document.getElementById('dynamicTypewriter');
  if (!el) return;

  const platforms = [
    { text: 'Taikry-Movies VIP-AI Pro 🚀', color: '#ffb703' },
    { text: 'Youku (优酷 VIP Dramas & 1080P) 💎', color: '#0099ff' },
    { text: 'Bilibili (哔哩哔哩 Anime & Donghua) 🌸', color: '#fb7299' },
    { text: 'KissKH (K-Drama, C-Drama & Anime) 🍿', color: '#ec4899' },
    { text: 'WeTV & Tencent Video (1080P) 🎬', color: '#00d2ff' },
    { text: 'Hongguo Duanju (紅果短劇) 🎬', color: '#ff416c' },
    { text: 'DramaBox VIP (Full Unlocked) 💎', color: '#b388ff' },
    { text: 'iQIYI VIP Dramas & Movies 🍿', color: '#00ea74' },
    { text: 'ReelShort & ShortTV ⚡', color: '#ff8c00' }
  ];

  let currentIdx = 0;
  let charIdx = 0;
  let isDeleting = false;

  function typeTick() {
    const item = platforms[currentIdx];
    const fullText = item.text;

    if (isDeleting) {
      charIdx--;
      el.textContent = fullText.substring(0, charIdx);
    } else {
      charIdx++;
      el.textContent = fullText.substring(0, charIdx);
      if (item.color) {
        el.style.color = item.color;
        el.style.textShadow = `0 0 18px ${item.color}99`;
      }
    }

    let speed = isDeleting ? 30 : 65;

    if (!isDeleting && charIdx === fullText.length) {
      // Pause at end of text
      speed = 2200;
      isDeleting = true;
    } else if (isDeleting && charIdx === 0) {
      isDeleting = false;
      currentIdx = (currentIdx + 1) % platforms.length;
      speed = 380; // Pause before next phrase
    }

    setTimeout(typeTick, speed);
  }

  typeTick();
}

function setupEventListeners() {
  // Navigation Category Tabs
  document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', (e) => {
      document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      const cat = tab.dataset.cat;
      state.currentCategory = cat;
      if (cat === 'all' || cat === 'hongguo') {
        loadHomepageSections('real-drama');
      } else if (cat === 'youku') {
        loadYoukuSection();
      } else if (cat === 'bilibili') {
        loadBilibiliSection();
      } else if (cat === 'kisskh') {
        loadKisskhSection();
      } else if (cat === 'wetv') {
        loadWetvSection();
      } else if (cat === 'dramabox') {
        loadDramaboxSection();
      } else if (cat === 'iqiyi') {
        loadIqiyiSection();
      } else {
        loadHomepageSections(cat);
      }
    });
  });

  // Search & URL Paste Input
  elements.searchActionBtn.addEventListener('click', executeSearch);
  elements.searchInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') executeSearch();
  });

  elements.searchInput.addEventListener('input', (e) => {
    const val = e.target.value.trim();
    elements.searchClearBtn.style.display = val ? 'flex' : 'none';

    // Auto-detect link paste (Youku, Bilibili, KissKH, WeTV, Hongguo, DramaBox, iQIYI, or direct ID)
    if (
      val.includes('youku.com') ||
      val.includes('youku.tv') ||
      val.includes('bilibili.com') ||
      val.includes('bilibili.tv') ||
      val.includes('bili.im') ||
      val.includes('kisskh') ||
      val.includes('wetv.vip') ||
      val.includes('v.qq.com') ||
      val.includes('hongguoduanju.com') ||
      val.includes('dramabox') ||
      val.includes('iqiyi.com') ||
      val.includes('iq.com') ||
      (val.length >= 8 && /^\d+$/.test(val))
    ) {
      executeSearch();
    }
  });

  elements.searchClearBtn.addEventListener('click', () => {
    elements.searchInput.value = '';
    elements.searchClearBtn.style.display = 'none';
    closeSearchResults();
    elements.searchInput.focus();
  });

  // Folder Settings Controls
  if (elements.openFolderModalBtn) {
    elements.openFolderModalBtn.addEventListener('click', openFolderModal);
  }
  if (elements.btnBrowseWindowsFolder) {
    elements.btnBrowseWindowsFolder.addEventListener('click', browseWindowsFolder);
  }
  if (elements.btnApplyFolder) {
    elements.btnApplyFolder.addEventListener('click', applyFolderSettings);
  }
  if (elements.btnSaveDramaboxToken) {
    elements.btnSaveDramaboxToken.addEventListener('click', saveDramaboxTokenSettings);
  }

  // VIP License Modal
  const licBtn = document.getElementById('openLicenseModalBtn');
  if (licBtn) {
    licBtn.addEventListener('click', (e) => {
      e.preventDefault();
      openLicenseModal('aba');
    });
  }

  // Drawer Toggle
  elements.toggleDrawerBtn.addEventListener('click', () => toggleDownloadDrawer(true));

  // Modal Batch Download Buttons
  elements.btnDownloadAll.addEventListener('click', startDownloadAllCurrentDrama);
  elements.btnDownloadSelected.addEventListener('click', startDownloadSelectedCurrentDrama);
}

// ─── Data Loading ──────────────────────────────────────────────────────────

// ─── Data Loading & Category Browsing ──────────────────────────────────────

let hongguoCurrentPage = 1;
let hongguoCurrentCategory = 'real-drama';
let hongguoTotalPages = 1;

let dramaboxCurrentPage = 1;
let dramaboxCurrentGenre = '204';
let dramaboxTotalPages = 1;

let iqiyiCurrentPage = 1;
let iqiyiCurrentGenre = '2';
let iqiyiTotalPages = 1;

async function loadHomepageSections(selectedGenreId = 'real-drama', page = 1, append = false) {
  if (!append) {
    hongguoCurrentPage = 1;
    hongguoCurrentCategory = selectedGenreId;
    elements.sectionsWrapper.innerHTML = '';
    elements.pageSkeleton.style.display = 'block';
    elements.sectionsWrapper.appendChild(elements.pageSkeleton);
  } else {
    hongguoCurrentPage = page;
  }

  try {
    // 1. Fetch Hongguo genres
    const genresRes = await fetch('/api/hongguo/genres');
    const genresData = await genresRes.json();
    const genres = genresData.genres || [];

    // 2. Featured view (home sections)
    if (hongguoCurrentCategory === 'featured') {
      const res = await fetch('/api/home');
      const data = await res.json();
      const sections = data.sections || [];
      elements.pageSkeleton.style.display = 'none';

      const chipsEl = document.createElement('div');
      chipsEl.className = 'section-container';

      let chipsHtml = '<div class="genre-filter-bar">';
      genres.forEach(g => {
        const isActive = g.id === hongguoCurrentCategory;
        chipsHtml += `<button class="genre-chip ${isActive ? 'hongguo-active' : ''}" data-hg-genre="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      chipsEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              រឿងភាគពេញនិយមប្រចាំថ្ងៃ
              <span class="section-title-arrow">&gt;</span>
            </h2>
          </div>
        </div>
        ${chipsHtml}
      `;
      elements.sectionsWrapper.appendChild(chipsEl);

      chipsEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadHomepageSections(btn.dataset.hgGenre, 1, false);
        });
      });

      renderSections(sections, true);
      return;
    }

    // 3. Paginated category or search tag
    const res = await fetch(`/api/category/${encodeURIComponent(hongguoCurrentCategory)}?page=${hongguoCurrentPage}`);
    const data = await res.json();
    const items = data.items || [];
    hongguoTotalPages = data.pages || 1;
    const hasMore = data.has_more || (hongguoCurrentPage < hongguoTotalPages);

    elements.pageSkeleton.style.display = 'none';

    if (!append) {
      const sectionEl = document.createElement('section');
      sectionEl.className = 'section-container';

      let chipsHtml = '<div class="genre-filter-bar">';
      genres.forEach(g => {
        const isActive = g.id === hongguoCurrentCategory;
        chipsHtml += `<button class="genre-chip ${isActive ? 'hongguo-active' : ''}" data-hg-genre="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      const activeObj = genres.find(g => g.id === hongguoCurrentCategory);
      const titleLabel = activeObj ? activeObj.name : `រឿងភាគ ${hongguoCurrentCategory}`;

      sectionEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              ${escapeHtml(titleLabel)}
              <span class="section-title-arrow">&gt;</span>
            </h2>
            <span class="section-badge" id="hongguoCountBadge">${items.length} រឿង • ទំព័រ ${hongguoCurrentPage}/${hongguoTotalPages}</span>
          </div>
        </div>
        ${chipsHtml}
        <div class="drama-grid" id="hongguoGrid"></div>
        <div class="load-more-wrap" id="hongguoLoadMoreWrap" style="${hasMore ? '' : 'display:none;'}">
          <button class="btn-load-more hongguo-btn" id="btnHongguoLoadMore">
            <span class="material-symbols-outlined">download_for_offline</span>
            <span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${hongguoCurrentPage + 1})</span>
          </button>
        </div>
      `;

      elements.sectionsWrapper.appendChild(sectionEl);

      // Bind genre chips
      sectionEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadHomepageSections(btn.dataset.hgGenre, 1, false);
        });
      });

      // Bind Load More button
      const loadMoreBtn = sectionEl.querySelector('#btnHongguoLoadMore');
      if (loadMoreBtn) {
        loadMoreBtn.addEventListener('click', () => {
          loadMoreBtn.disabled = true;
          loadMoreBtn.innerHTML = `<span>កំពុងទាញយក...</span>`;
          loadHomepageSections(hongguoCurrentCategory, hongguoCurrentPage + 1, true);
        });
      }

      const gridEl = sectionEl.querySelector('#hongguoGrid');
      items.forEach(video => {
        video.platform = 'hongguo';
        const card = createDramaCard(video);
        gridEl.appendChild(card);
      });
    } else {
      // Append mode: add items into existing grid
      const gridEl = document.getElementById('hongguoGrid');
      if (gridEl) {
        items.forEach(video => {
          video.platform = 'hongguo';
          const card = createDramaCard(video);
          gridEl.appendChild(card);
        });
      }

      // Update badge
      const badge = document.getElementById('hongguoCountBadge');
      if (badge && gridEl) {
        const totalCards = gridEl.querySelectorAll('.drama-card').length;
        badge.textContent = `${totalCards} រឿង • ទំព័រ ${hongguoCurrentPage}/${hongguoTotalPages}`;
      }

      // Update load more button
      const loadMoreWrap = document.getElementById('hongguoLoadMoreWrap');
      const loadMoreBtn = document.getElementById('btnHongguoLoadMore');
      if (loadMoreWrap && loadMoreBtn) {
        if (hasMore) {
          loadMoreWrap.style.display = 'flex';
          loadMoreBtn.disabled = false;
          loadMoreBtn.innerHTML = `<span class="material-symbols-outlined">download_for_offline</span><span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${hongguoCurrentPage + 1})</span>`;
        } else {
          loadMoreWrap.style.display = 'none';
        }
      }
    }
  } catch (err) {
    elements.pageSkeleton.style.display = 'none';
    showToast(`Error loading Hongguo: ${err.message}`, 'error');
  }
}

async function loadCategoryDramas(categorySlug) {
  loadHomepageSections(categorySlug, 1, false);
}

async function loadDramaboxSection(selectedGenreId = '204', page = 1, append = false) {
  if (!append) {
    dramaboxCurrentPage = 1;
    dramaboxCurrentGenre = String(selectedGenreId);
    elements.sectionsWrapper.innerHTML = '';
    elements.pageSkeleton.style.display = 'block';
    elements.sectionsWrapper.appendChild(elements.pageSkeleton);
  } else {
    dramaboxCurrentPage = page;
  }

  try {
    // 1. Fetch categories
    const genresRes = await fetch('/api/dramabox/genres');
    const genresData = await genresRes.json();
    const genres = genresData.genres || [];

    // 2. Fetch dramas for this genre and page
    const itemsRes = await fetch(`/api/dramabox/genres/${dramaboxCurrentGenre}?page=${dramaboxCurrentPage}`);
    const itemsData = await itemsRes.json();
    const items = itemsData.items || [];
    dramaboxTotalPages = itemsData.pages || 1;
    const hasMore = itemsData.has_more || (dramaboxCurrentPage < dramaboxTotalPages);

    elements.pageSkeleton.style.display = 'none';

    if (!append) {
      const sectionEl = document.createElement('section');
      sectionEl.className = 'section-container';

      const activeGenres = genres.length > 0 ? genres : [
        { id: '204', name: 'ទាំងអស់' },
        { id: '534', name: 'មនុស្សចចក' },
        { id: '161', name: 'មនោសញ្ចេតនា' },
        { id: '260', name: 'សងសឹក' },
        { id: '258', name: 'មហាសេដ្ឋី' },
        { id: '269', name: 'នាយកប្រតិបត្តិ CEO' },
        { id: '249', name: 'តួស្រីឆ្នើម' },
        { id: '251', name: 'អាពាហ៍ពិពាហ៍កិច្ចសន្យា' },
        { id: '261', name: 'វាយបកយកជ័យ' }
      ];

      let chipsHtml = '<div class="genre-filter-bar">';
      activeGenres.forEach(g => {
        const isActive = String(g.id) === dramaboxCurrentGenre;
        chipsHtml += `<button class="genre-chip ${isActive ? 'active' : ''}" data-genre-id="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      const curGenreObj = activeGenres.find(g => String(g.id) === dramaboxCurrentGenre);
      const genreTitle = curGenreObj ? curGenreObj.name : 'ទាំងអស់';

      sectionEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              DramaBox (${escapeHtml(genreTitle)})
              <span class="section-title-arrow">&gt;</span>
            </h2>
            <span class="section-badge" id="dramaboxCountBadge">${items.length} រឿង • ទំព័រ ${dramaboxCurrentPage}/${dramaboxTotalPages}</span>
          </div>
        </div>
        ${chipsHtml}
        <div class="drama-grid" id="dramaboxGrid"></div>
        <div class="load-more-wrap" id="dramaboxLoadMoreWrap" style="${hasMore ? '' : 'display:none;'}">
          <button class="btn-load-more dramabox-btn" id="btnDramaboxLoadMore">
            <span class="material-symbols-outlined">download_for_offline</span>
            <span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${dramaboxCurrentPage + 1})</span>
          </button>
        </div>
      `;

      elements.sectionsWrapper.appendChild(sectionEl);

      // Event listeners on genre chips
      sectionEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadDramaboxSection(btn.dataset.genreId, 1, false);
        });
      });

      // Event listener on Load More button
      const loadMoreBtn = sectionEl.querySelector('#btnDramaboxLoadMore');
      if (loadMoreBtn) {
        loadMoreBtn.addEventListener('click', () => {
          loadMoreBtn.disabled = true;
          loadMoreBtn.innerHTML = `<span>កំពុងទាញយក...</span>`;
          loadDramaboxSection(dramaboxCurrentGenre, dramaboxCurrentPage + 1, true);
        });
      }

      const gridEl = sectionEl.querySelector('#dramaboxGrid');
      items.forEach(video => {
        video.platform = 'dramabox';
        const card = createDramaCard(video);
        gridEl.appendChild(card);
      });
    } else {
      // Append mode: add items into existing grid
      const gridEl = document.getElementById('dramaboxGrid');
      if (gridEl) {
        items.forEach(video => {
          video.platform = 'dramabox';
          const card = createDramaCard(video);
          gridEl.appendChild(card);
        });
      }

      // Update badge
      const badge = document.getElementById('dramaboxCountBadge');
      if (badge && gridEl) {
        const totalCards = gridEl.querySelectorAll('.drama-card').length;
        badge.textContent = `${totalCards} រឿង • ទំព័រ ${dramaboxCurrentPage}/${dramaboxTotalPages}`;
      }

      // Update load more button
      const loadMoreWrap = document.getElementById('dramaboxLoadMoreWrap');
      const loadMoreBtn = document.getElementById('btnDramaboxLoadMore');
      if (loadMoreWrap && loadMoreBtn) {
        if (hasMore) {
          loadMoreWrap.style.display = 'flex';
          loadMoreBtn.disabled = false;
          loadMoreBtn.innerHTML = `<span class="material-symbols-outlined">download_for_offline</span><span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${dramaboxCurrentPage + 1})</span>`;
        } else {
          loadMoreWrap.style.display = 'none';
        }
      }
    }
  } catch (err) {
    elements.pageSkeleton.style.display = 'none';
    showToast(`Error loading DramaBox: ${err.message}`, 'error');
  }
}

async function loadIqiyiSection(selectedChannelId = '2', page = 1, append = false) {
  if (!append) {
    iqiyiCurrentPage = 1;
    iqiyiCurrentGenre = String(selectedChannelId);
    elements.sectionsWrapper.innerHTML = '';
    elements.pageSkeleton.style.display = 'block';
    elements.sectionsWrapper.appendChild(elements.pageSkeleton);
  } else {
    iqiyiCurrentPage = page;
  }

  const defaultGenres = [
    { id: '2', name: 'រឿងភាគទូរទស្សន៍ (TV Series)' },
    { id: '31', name: 'រឿងភាគខ្លី (Short Dramas)' },
    { id: '4', name: 'រឿងគំនូរជីវចល (Anime)' },
    { id: '1', name: 'ភាពយន្តខ្នាតធំ (Movies)' },
    { id: '6', name: 'កម្មវិធីកម្សាន្ត (Variety Shows)' }
  ];

  try {
    let genres = defaultGenres;
    try {
      const genresRes = await fetch('/api/iqiyi/genres');
      if (genresRes.ok) {
        const gData = await genresRes.json();
        if (gData.genres && gData.genres.length > 0) genres = gData.genres;
      }
    } catch (e) { }

    let items = [];
    let hasMore = false;
    try {
      const itemsRes = await fetch(`/api/iqiyi/category/${iqiyiCurrentGenre}?page=${iqiyiCurrentPage}`);
      if (itemsRes.ok) {
        const itemsData = await itemsRes.json();
        items = itemsData.items || [];
        iqiyiTotalPages = itemsData.pages || 1;
        hasMore = itemsData.has_more || (iqiyiCurrentPage < iqiyiTotalPages);
      }
    } catch (e) { }

    if (items.length === 0 && !append) {
      items = [
        {
          series_id: "https://www.iqiyi.com/a_19rrh8vyqd.html",
          title: "狂飙 (The Knockout)",
          cover: "https://pic0.iqiyipic.com/image/20231113/8b/04/a_100476174_m_601_m44.jpg",
          badge: "iQIYI • 39 ភាគពេញ",
          episode_cnt: 39,
          platform: "iqiyi"
        },
        {
          series_id: "https://www.iqiyi.com/a_19rrhb4hbd.html",
          title: "苍兰诀 (Love Between Fairy and Devil)",
          cover: "https://pic6.iqiyipic.com/image/20260929/fd/8f/a_100801066_m_601_m5.jpg",
          badge: "iQIYI • 36 ភាគពេញ",
          episode_cnt: 36,
          platform: "iqiyi"
        },
        {
          series_id: "https://www.iqiyi.com/a_19rrhb60y5.html",
          title: "莲花楼 (Mysterious Lotus Casebook)",
          cover: "https://pic9.iqiyipic.com/image/20260928/28/fb/a_100801025_m_601_m11.jpg",
          badge: "iQIYI • 40 ភាគពេញ",
          episode_cnt: 40,
          platform: "iqiyi"
        },
        {
          series_id: "https://www.iqiyi.com/a_19rrhb09ed.html",
          title: "卿卿日常 (New Life Begins)",
          cover: "https://pic3.iqiyipic.com/image/20260924/04/6c/a_100620581_m_601_m8.jpg",
          badge: "iQIYI • 40 ភាគពេញ",
          episode_cnt: 40,
          platform: "iqiyi"
        }
      ];
    }

    elements.pageSkeleton.style.display = 'none';

    if (!append) {
      const sectionEl = document.createElement('section');
      sectionEl.className = 'section-container';
      sectionEl.style.marginTop = '28px';

      let chipsHtml = '<div class="genre-filter-bar">';
      genres.forEach(g => {
        const isActive = String(g.id) === iqiyiCurrentGenre;
        chipsHtml += `<button class="genre-chip ${isActive ? 'active' : ''}" data-iq-genre="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      const curGenreObj = genres.find(g => String(g.id) === iqiyiCurrentGenre);
      const genreTitle = curGenreObj ? curGenreObj.name : 'iQIYI Dramas';

      sectionEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              iQIYI (${escapeHtml(genreTitle)})
              <span class="section-title-arrow">&gt;</span>
            </h2>
            <span class="section-badge" id="iqiyiCountBadge">${items.length} រឿង • ទំព័រ ${iqiyiCurrentPage}/${iqiyiTotalPages}</span>
          </div>
        </div>

        <div style="background: rgba(0, 234, 116, 0.08); border: 1px solid rgba(0, 234, 116, 0.25); border-radius: var(--radius-lg); padding: 16px 22px; margin-bottom: 20px; display: flex; flex-direction: column; gap: 12px;">
          <div style="display: flex; align-items: center; gap: 10px;">
            <span class="material-symbols-outlined" style="font-size: 22px; color: #00ea74;">link</span>
            <div style="font-weight: 700; color: #ffffff; font-size: 14px;">ទាញយកភ្លាមៗតាមតំណភ្ជាប់ iQIYI (Direct Link / Album Extractor)</div>
          </div>
          <div style="display: flex; gap: 10px;">
            <input type="text" id="iqiyiDirectInput" placeholder="បិទភ្ជាប់ Link iQIYI នៅទីនេះ (ឧទាហរណ៍៖ https://www.iqiyi.com/a_...html ឬ https://www.iqiyi.com/v_...html)..." style="flex: 1; background: #151a26; border: 1px solid #293248; border-radius: 8px; padding: 10px 14px; color: #fff; font-size: 13px; outline: none;" />
            <button id="iqiyiDirectBtn" class="btn btn-primary" style="background: linear-gradient(135deg, #00ba5f, #00ea74); border: none; padding: 0 18px; font-weight: 600; cursor: pointer; border-radius: 8px; display: flex; align-items: center; gap: 6px; white-space: nowrap;">
              <span class="material-symbols-outlined">bolt</span>
              <span>វិភាគ & ទាញយក</span>
            </button>
          </div>
        </div>

        ${chipsHtml}
        <div class="drama-grid" id="iqiyiGrid"></div>
        <div class="load-more-wrap" id="iqiyiLoadMoreWrap" style="${hasMore ? '' : 'display:none;'}">
          <button class="btn-load-more" id="btnIqiyiLoadMore" style="background: #192820; border-color: rgba(0, 234, 116, 0.4); color: #00ea74;">
            <span class="material-symbols-outlined">download_for_offline</span>
            <span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${iqiyiCurrentPage + 1})</span>
          </button>
        </div>
      `;

      elements.sectionsWrapper.appendChild(sectionEl);

      const directInput = sectionEl.querySelector('#iqiyiDirectInput');
      const directBtn = sectionEl.querySelector('#iqiyiDirectBtn');
      if (directBtn && directInput) {
        const doDirect = () => {
          const u = directInput.value.trim();
          if (u) {
            elements.searchInput.value = u;
            executeSearch();
          }
        };
        directBtn.addEventListener('click', doDirect);
        directInput.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') doDirect();
        });
      }

      sectionEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadIqiyiSection(btn.dataset.iqGenre, 1, false);
        });
      });

      const loadMoreBtn = sectionEl.querySelector('#btnIqiyiLoadMore');
      if (loadMoreBtn) {
        loadMoreBtn.addEventListener('click', () => {
          loadMoreBtn.disabled = true;
          loadMoreBtn.innerHTML = `<span>កំពុងទាញយក...</span>`;
          loadIqiyiSection(iqiyiCurrentGenre, iqiyiCurrentPage + 1, true);
        });
      }

      const gridEl = sectionEl.querySelector('#iqiyiGrid');
      items.forEach(video => {
        video.platform = 'iqiyi';
        const card = createDramaCard(video);
        gridEl.appendChild(card);
      });
    } else {
      const gridEl = document.getElementById('iqiyiGrid');
      if (gridEl) {
        items.forEach(video => {
          video.platform = 'iqiyi';
          const card = createDramaCard(video);
          gridEl.appendChild(card);
        });
      }

      const badge = document.getElementById('iqiyiCountBadge');
      if (badge && gridEl) {
        const totalCards = gridEl.querySelectorAll('.drama-card').length;
        badge.textContent = `${totalCards} រឿង • ទំព័រ ${iqiyiCurrentPage}/${iqiyiTotalPages}`;
      }

      const loadMoreWrap = document.getElementById('iqiyiLoadMoreWrap');
      const loadMoreBtn = document.getElementById('btnIqiyiLoadMore');
      if (loadMoreWrap && loadMoreBtn) {
        if (hasMore) {
          loadMoreWrap.style.display = 'flex';
          loadMoreBtn.disabled = false;
          loadMoreBtn.innerHTML = `<span class="material-symbols-outlined">download_for_offline</span><span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${iqiyiCurrentPage + 1})</span>`;
        } else {
          loadMoreWrap.style.display = 'none';
        }
      }
    }
  } catch (err) {
    elements.pageSkeleton.style.display = 'none';
    showToast(`Error loading iQIYI: ${err.message}`, 'error');
  }
}

// ─── WeTV Section Loader ───────────────────────────────────────────────────

let wetvCurrentPage = 1;
let wetvCurrentGenre = 'drama';
let wetvTotalPages = 1;

async function loadWetvSection(selectedGenre = 'drama', page = 1, append = false) {
  if (!append) {
    wetvCurrentPage = 1;
    wetvCurrentGenre = selectedGenre;
    elements.sectionsWrapper.innerHTML = '';
    elements.pageSkeleton.style.display = 'block';
    elements.sectionsWrapper.appendChild(elements.pageSkeleton);
  } else {
    wetvCurrentPage = page;
  }

  const defaultGenres = [
    { id: 'drama', name: 'រឿងភាគទូរទស្សន៍ (TV Dramas)' },
    { id: 'movie', name: 'ភាពយន្តខ្នាតធំ (Movies)' },
    { id: 'anime', name: 'រឿងគំនូរជីវចល (Anime/Donghua)' },
    { id: 'variety', name: 'កម្មវិធីកម្សាន្ត (Variety Shows)' },
    { id: 'short_drama', name: 'រឿងភាគខ្លី (Mini-Series)' }
  ];

  try {
    let genres = defaultGenres;
    try {
      const gRes = await fetch('/api/wetv/genres');
      if (gRes.ok) {
        const gData = await gRes.json();
        if (gData.genres && gData.genres.length > 0) genres = gData.genres;
      }
    } catch (e) {}

    let items = [];
    try {
      const itRes = await fetch(`/api/wetv/category/${wetvCurrentGenre}?page=${wetvCurrentPage}`);
      if (itRes.ok) {
        const itData = await itRes.json();
        items = itData.items || [];
      }
    } catch (e) {}

    elements.pageSkeleton.style.display = 'none';

    if (!append) {
      const sectionEl = document.createElement('section');
      sectionEl.className = 'section-container';

      let chipsHtml = '<div class="genre-filter-bar">';
      genres.forEach(g => {
        const isActive = g.id === wetvCurrentGenre;
        chipsHtml += `<button class="genre-chip ${isActive ? 'active' : ''}" data-wetv-genre="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      const curGenreObj = genres.find(g => g.id === wetvCurrentGenre);
      const genreTitle = curGenreObj ? curGenreObj.name : 'WeTV Dramas';

      sectionEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              WeTV • Tencent Video (${escapeHtml(genreTitle)})
              <span class="section-title-arrow">&gt;</span>
            </h2>
            <span class="section-badge" id="wetvCountBadge">${items.length} រឿង</span>
          </div>
        </div>

        <div style="background: rgba(0, 114, 255, 0.08); border: 1px solid rgba(0, 210, 255, 0.25); border-radius: var(--radius-lg); padding: 16px 22px; margin-bottom: 20px; display: flex; flex-direction: column; gap: 12px;">
          <div style="display: flex; align-items: center; gap: 10px;">
            <span class="material-symbols-outlined" style="font-size: 22px; color: #00d2ff;">link</span>
            <div style="font-weight: 700; color: #f8fafc; font-size: 14px;">ទាញយកដោយផ្ទាល់តាមរយៈ Link WeTV / Tencent Video</div>
          </div>
          <p style="font-size: 12.5px; color: #94a3b8; margin: 0; line-height: 1.5;">
            អ្នកអាចចម្លង Link រឿងពី <strong>wetv.vip</strong> ឬ <strong>v.qq.com</strong> (ឧទាហរណ៍: <code>https://wetv.vip/en/play/94jt6sxiwsjw5n6</code>) រួចបិទភ្ជាប់ក្នុងប្រអប់ស្វែងរកខាងលើ ដើម្បីទាញយកបានគ្រប់ភាគទាំងអស់ 1080P Full HD!
          </p>
        </div>

        ${chipsHtml}
        <div class="drama-grid" id="wetvGrid"></div>
      `;

      elements.sectionsWrapper.appendChild(sectionEl);

      sectionEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadWetvSection(btn.dataset.wetvGenre, 1, false);
        });
      });

      const gridEl = sectionEl.querySelector('#wetvGrid');
      items.forEach(video => {
        video.platform = 'wetv';
        const card = createDramaCard(video);
        gridEl.appendChild(card);
      });
    }
  } catch (err) {
    elements.pageSkeleton.style.display = 'none';
    showToast(`Error loading WeTV: ${err.message}`, 'error');
  }
}

// ─── KissKH Section Loader ──────────────────────────────────────────────────

let kisskhCurrentPage = 1;
let kisskhCurrentGenre = 'all';
let kisskhTotalPages = 1;

async function loadKisskhSection(selectedGenre = 'all', page = 1, append = false) {
  if (!append) {
    kisskhCurrentPage = 1;
    kisskhCurrentGenre = String(selectedGenre);
    elements.sectionsWrapper.innerHTML = '';
    elements.pageSkeleton.style.display = 'block';
    elements.sectionsWrapper.appendChild(elements.pageSkeleton);
  } else {
    kisskhCurrentPage = page;
  }

  const defaultGenres = [
    { id: 'all', name: 'ទាំងអស់ (All)' },
    { id: 'km_sub', name: '🇰🇭 មានអក្សរខ្មែរ (Khmer Sub)' },
    { id: 'korea', name: '🇰🇷 រឿងភាគកូរ៉េ (K-Drama)' },
    { id: 'china', name: '🇨🇳 រឿងភាគចិន (C-Drama)' },
    { id: 'thai', name: '🇹🇭 រឿងភាគថៃ (Thai Drama)' },
    { id: 'anime', name: '🎌 គំនូរជីវចល (Anime)' },
    { id: 'movie', name: '🎬 ភាពយន្តខ្នាតធំ (Movies)' },
    { id: 'series', name: '📺 រឿងភាគទូរទស្សន៍ (TV Series)' },
    { id: 'japan', name: '🇯🇵 រឿងភាគជប៉ុន (J-Drama)' },
    { id: 'us', name: '🇺🇸 ហូលីវូដ / US Series' }
  ];

  try {
    let genres = defaultGenres;
    try {
      const genresRes = await fetch('/api/kisskh/genres');
      if (genresRes.ok) {
        const gData = await genresRes.json();
        if (gData.genres && gData.genres.length > 0) genres = gData.genres;
      }
    } catch (e) { }

    let items = [];
    let hasMore = false;
    try {
      const itemsRes = await fetch(`/api/kisskh/category/${encodeURIComponent(kisskhCurrentGenre)}?page=${kisskhCurrentPage}`);
      if (itemsRes.ok) {
        const itemsData = await itemsRes.json();
        items = itemsData.items || [];
        kisskhTotalPages = itemsData.pages || 1;
        hasMore = itemsData.has_more || (kisskhCurrentPage < kisskhTotalPages);
      }
    } catch (e) { }

    elements.pageSkeleton.style.display = 'none';

    if (!append) {
      const sectionEl = document.createElement('section');
      sectionEl.className = 'section-container';
      sectionEl.style.marginTop = '28px';

      let chipsHtml = '<div class="genre-filter-bar">';
      genres.forEach(g => {
        const isActive = String(g.id) === kisskhCurrentGenre;
        chipsHtml += `<button class="genre-chip ${isActive ? 'kisskh-active' : ''}" data-kisskh-genre="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      const curGenreObj = genres.find(g => String(g.id) === kisskhCurrentGenre);
      const genreTitle = curGenreObj ? curGenreObj.name : 'KissKH Dramas';

      sectionEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              KissKH (${escapeHtml(genreTitle)})
              <span class="section-title-arrow">&gt;</span>
            </h2>
            <span class="section-badge" id="kisskhCountBadge" style="background: rgba(236, 72, 153, 0.2); border-color: rgba(236, 72, 153, 0.4); color: #f472b6;">
              ${items.length} រឿង • ទំព័រ ${kisskhCurrentPage}/${kisskhTotalPages}
            </span>
          </div>
        </div>

        <!-- Direct KissKH URL Paste Box -->
        <div style="background: linear-gradient(135deg, rgba(236, 72, 153, 0.08), rgba(139, 92, 246, 0.08)); border: 1px solid rgba(236, 72, 153, 0.25); border-radius: 12px; padding: 14px 18px; margin-bottom: 20px;">
          <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;">
            <div style="display: flex; align-items: center; gap: 8px;">
              <span class="material-symbols-outlined" style="color: #ec4899; font-size: 20px;">movie</span>
              <strong style="color: #fff; font-size: 14px;">ទាញយកដោយផ្ទាល់ពី KissKH (kisskh.do)</strong>
            </div>
            <span style="font-size: 11.5px; background: rgba(236, 72, 153, 0.2); color: #f472b6; padding: 2px 8px; border-radius: 4px; border: 1px solid rgba(236, 72, 153, 0.35);">
              Full 720P/1080P + Khmer/EN Sub
            </span>
          </div>
          <div style="display: flex; gap: 10px; margin-bottom: 8px;">
            <input type="text" id="kisskhDirectInput" placeholder="បិទភ្ជាប់ Link KissKH នៅទីនេះ (ឧទាហរណ៍៖ https://kisskh.do/Drama/Dangerous-Queen?id=11670)..." style="flex: 1; background: #151a26; border: 1px solid #293248; border-radius: 8px; padding: 10px 14px; color: #fff; font-size: 13px; outline: none;" />
            <button id="kisskhDirectBtn" class="btn btn-primary" style="background: linear-gradient(135deg, #ec4899, #8b5cf6); border: none; padding: 0 18px; font-weight: 600; cursor: pointer; border-radius: 8px; display: flex; align-items: center; gap: 6px; white-space: nowrap;">
              <span class="material-symbols-outlined">bolt</span>
              <span>វិភាគ & ទាញយក</span>
            </button>
          </div>
          <p style="font-size: 12px; color: #94a3b8; margin: 0; line-height: 1.5;">
            គាំទ្ររឿងភាគកូរ៉េ (K-Drama), ចិន (C-Drama), ថៃ, Anime និងភាពយន្តល្បីៗ រួមទាំងការទាញយក Subtitle ខ្មែរ (.srt) ដោយស្វ័យប្រវត្តិ!
          </p>
        </div>

        ${chipsHtml}
        <div class="drama-grid" id="kisskhGrid"></div>
        <div class="load-more-wrap" id="kisskhLoadMoreWrap" style="${hasMore ? '' : 'display:none;'}">
          <button class="btn-load-more kisskh-btn" id="btnKisskhLoadMore">
            <span class="material-symbols-outlined">download_for_offline</span>
            <span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${kisskhCurrentPage + 1})</span>
          </button>
        </div>
      `;

      elements.sectionsWrapper.appendChild(sectionEl);

      const directInput = sectionEl.querySelector('#kisskhDirectInput');
      const directBtn = sectionEl.querySelector('#kisskhDirectBtn');
      if (directBtn && directInput) {
        const doDirect = () => {
          const u = directInput.value.trim();
          if (u) {
            elements.searchInput.value = u;
            executeSearch();
          }
        };
        directBtn.addEventListener('click', doDirect);
        directInput.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') doDirect();
        });
      }

      sectionEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadKisskhSection(btn.dataset.kisskhGenre, 1, false);
        });
      });

      const loadMoreBtn = sectionEl.querySelector('#btnKisskhLoadMore');
      if (loadMoreBtn) {
        loadMoreBtn.addEventListener('click', () => {
          loadMoreBtn.disabled = true;
          loadMoreBtn.innerHTML = `<span>កំពុងទាញយក...</span>`;
          loadKisskhSection(kisskhCurrentGenre, kisskhCurrentPage + 1, true);
        });
      }

      const gridEl = sectionEl.querySelector('#kisskhGrid');
      items.forEach(video => {
        video.platform = 'kisskh';
        const card = createDramaCard(video);
        gridEl.appendChild(card);
      });
    } else {
      const gridEl = document.getElementById('kisskhGrid');
      if (gridEl) {
        items.forEach(video => {
          video.platform = 'kisskh';
          const card = createDramaCard(video);
          gridEl.appendChild(card);
        });
      }

      const badge = document.getElementById('kisskhCountBadge');
      if (badge && gridEl) {
        const totalCards = gridEl.querySelectorAll('.drama-card').length;
        badge.textContent = `${totalCards} រឿង • ទំព័រ ${kisskhCurrentPage}/${kisskhTotalPages}`;
      }

      const loadMoreWrap = document.getElementById('kisskhLoadMoreWrap');
      const loadMoreBtn = document.getElementById('btnKisskhLoadMore');
      if (loadMoreWrap && loadMoreBtn) {
        if (hasMore) {
          loadMoreWrap.style.display = 'flex';
          loadMoreBtn.disabled = false;
          loadMoreBtn.innerHTML = `<span class="material-symbols-outlined">download_for_offline</span><span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${kisskhCurrentPage + 1})</span>`;
        } else {
          loadMoreWrap.style.display = 'none';
        }
      }
    }
  } catch (err) {
    elements.pageSkeleton.style.display = 'none';
    showToast(`Error loading KissKH: ${err.message}`, 'error');
  }
}

// ─── Youku Section Loader ───────────────────────────────────────────────────

let youkuCurrentPage = 1;
let youkuCurrentGenre = 'drama';
let youkuTotalPages = 1;

async function loadYoukuSection(selectedGenre = 'drama', page = 1, append = false) {
  if (!append) {
    youkuCurrentPage = 1;
    youkuCurrentGenre = selectedGenre;
    elements.sectionsWrapper.innerHTML = '';
    elements.pageSkeleton.style.display = 'block';
    elements.sectionsWrapper.appendChild(elements.pageSkeleton);
  } else {
    youkuCurrentPage = page;
  }

  const defaultGenres = [
    { id: 'drama', name: 'រឿងភាគទូរទស្សន៍ (TV Dramas)' },
    { id: 'movie', name: 'ភាពយន្តខ្នាតធំ (Movies)' },
    { id: 'anime', name: 'រឿងគំនូរជីវចល (Anime/Donghua)' },
    { id: 'variety', name: 'កម្មវិធីកម្សាន្ត (Variety Shows)' },
    { id: 'short_drama', name: 'រឿងភាគខ្លី (Mini-Series)' }
  ];

  try {
    let genres = defaultGenres;
    try {
      const gRes = await fetch('/api/youku/genres');
      if (gRes.ok) {
        const gData = await gRes.json();
        if (gData.genres && gData.genres.length > 0) genres = gData.genres;
      }
    } catch (e) {}

    let items = [];
    let totalItems = 0;
    let hasMore = false;
    try {
      const itRes = await fetch(`/api/youku/category/${encodeURIComponent(youkuCurrentGenre)}?page=${youkuCurrentPage}`);
      if (itRes.ok) {
        const itData = await itRes.json();
        items = itData.items || [];
        youkuTotalPages = itData.pages || 1;
        totalItems = itData.total || items.length;
        hasMore = itData.has_more || (youkuCurrentPage < youkuTotalPages);
      }
    } catch (e) {}

    elements.pageSkeleton.style.display = 'none';

    if (!append) {
      const sectionEl = document.createElement('section');
      sectionEl.className = 'section-container';

      let chipsHtml = '<div class="genre-filter-bar">';
      genres.forEach(g => {
        const isActive = g.id === youkuCurrentGenre;
        chipsHtml += `<button class="genre-chip ${isActive ? 'active' : ''}" data-youku-genre="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      const curGenreObj = genres.find(g => g.id === youkuCurrentGenre);
      const genreTitle = curGenreObj ? curGenreObj.name : 'Youku Dramas';

      sectionEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              Youku • 优酷 (${escapeHtml(genreTitle)})
              <span class="section-title-arrow">&gt;</span>
            </h2>
            <span class="section-badge" id="youkuCountBadge" style="background: rgba(0, 153, 255, 0.2); border-color: rgba(0, 153, 255, 0.4); color: #38bdf8;">
              ${totalItems.toLocaleString()} រឿង • ទំព័រ ${youkuCurrentPage}/${youkuTotalPages}
            </span>
          </div>
        </div>

        <div style="background: linear-gradient(135deg, rgba(0, 153, 255, 0.08), rgba(59, 130, 246, 0.08)); border: 1px solid rgba(0, 153, 255, 0.25); border-radius: 12px; padding: 14px 18px; margin-bottom: 20px;">
          <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;">
            <div style="display: flex; align-items: center; gap: 8px;">
              <span class="material-symbols-outlined" style="color: #0099ff; font-size: 20px;">movie</span>
              <strong style="color: #fff; font-size: 14px;">ទាញយកដោយផ្ទាល់តាមរយៈ Link Youku (v.youku.com / youku.tv)</strong>
            </div>
            <span style="font-size: 11.5px; background: rgba(0, 153, 255, 0.2); color: #38bdf8; padding: 2px 8px; border-radius: 4px; border: 1px solid rgba(0, 153, 255, 0.35);">
              1080P Full HD VIP
            </span>
          </div>
          <div style="display: flex; gap: 10px; margin-bottom: 8px;">
            <input type="text" id="youkuDirectInput" placeholder="បិទភ្ជាប់ Link Youku (ឧទាហរណ៍៖ https://v.youku.com/v_show/id_XNTkwNDY1NjgwMA==.html ឬ ឈ្មោះរឿង)..." style="flex: 1; background: #151a26; border: 1px solid #293248; border-radius: 8px; padding: 10px 14px; color: #fff; font-size: 13px; outline: none;" />
            <button id="youkuDirectBtn" class="btn btn-primary" style="background: linear-gradient(135deg, #0099ff, #2563eb); border: none; padding: 0 18px; font-weight: 600; cursor: pointer; border-radius: 8px; display: flex; align-items: center; gap: 6px; white-space: nowrap;">
              <span class="material-symbols-outlined">bolt</span>
              <span>វិភាគ & ទាញយក</span>
            </button>
          </div>
          <p style="font-size: 12px; color: #94a3b8; margin: 0; line-height: 1.5;">
            អ្នកអាចចម្លង Link រឿងពី <strong>v.youku.com</strong> ឬ <strong>youku.tv</strong> ឬវាយឈ្មោះរឿងចិនដូចជា <em>长月烬明, 偷偷藏不住, 墨雨云间</em> រួចបិទភ្ជាប់ក្នុងប្រអប់ស្វែងរកដើម្បីទាញយក!
          </p>
        </div>

        ${chipsHtml}
        <div class="drama-grid" id="youkuGrid"></div>
        <div class="load-more-wrap" id="youkuLoadMoreWrap" style="${hasMore ? '' : 'display:none;'}">
          <button class="btn-load-more youku-btn" id="btnYoukuLoadMore" style="background: linear-gradient(135deg, rgba(0, 153, 255, 0.2), rgba(37, 99, 235, 0.2)); border: 1px solid rgba(0, 153, 255, 0.4); color: #38bdf8;">
            <span class="material-symbols-outlined">download_for_offline</span>
            <span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${youkuCurrentPage + 1})</span>
          </button>
        </div>
      `;

      elements.sectionsWrapper.appendChild(sectionEl);

      const directInput = sectionEl.querySelector('#youkuDirectInput');
      const directBtn = sectionEl.querySelector('#youkuDirectBtn');
      if (directBtn && directInput) {
        const doDirect = () => {
          const u = directInput.value.trim();
          if (u) {
            elements.searchInput.value = u;
            executeSearch();
          }
        };
        directBtn.addEventListener('click', doDirect);
        directInput.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') doDirect();
        });
      }

      sectionEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadYoukuSection(btn.dataset.youkuGenre, 1, false);
        });
      });

      const loadMoreBtn = sectionEl.querySelector('#btnYoukuLoadMore');
      if (loadMoreBtn) {
        loadMoreBtn.addEventListener('click', () => {
          loadMoreBtn.disabled = true;
          loadMoreBtn.innerHTML = `<span>កំពុងទាញយក...</span>`;
          loadYoukuSection(youkuCurrentGenre, youkuCurrentPage + 1, true);
        });
      }

      const gridEl = sectionEl.querySelector('#youkuGrid');
      items.forEach(video => {
        video.platform = 'youku';
        const card = createDramaCard(video);
        gridEl.appendChild(card);
      });
    } else {
      const gridEl = document.getElementById('youkuGrid');
      if (gridEl) {
        items.forEach(video => {
          video.platform = 'youku';
          const card = createDramaCard(video);
          gridEl.appendChild(card);
        });
      }

      const badge = document.getElementById('youkuCountBadge');
      if (badge && gridEl) {
        const totalCards = gridEl.querySelectorAll('.drama-card').length;
        badge.textContent = `${totalItems.toLocaleString()} រឿង • បានផ្ទុក ${totalCards} រឿង • ទំព័រ ${youkuCurrentPage}/${youkuTotalPages}`;
      }

      const loadMoreWrap = document.getElementById('youkuLoadMoreWrap');
      const loadMoreBtn = document.getElementById('btnYoukuLoadMore');
      if (loadMoreWrap && loadMoreBtn) {
        if (hasMore) {
          loadMoreWrap.style.display = 'flex';
          loadMoreBtn.disabled = false;
          loadMoreBtn.innerHTML = `<span class="material-symbols-outlined">download_for_offline</span><span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${youkuCurrentPage + 1})</span>`;
        } else {
          loadMoreWrap.style.display = 'none';
        }
      }
    }
  } catch (err) {
    elements.pageSkeleton.style.display = 'none';
    showToast(`Error loading Youku: ${err.message}`, 'error');
  }
}

// ─── Bilibili Section Loader ────────────────────────────────────────────────

let bilibiliCurrentPage = 1;
let bilibiliCurrentGenre = 'anime';
let bilibiliTotalPages = 1;

async function loadBilibiliSection(selectedGenre = 'anime', page = 1, append = false) {
  if (!append) {
    bilibiliCurrentPage = 1;
    bilibiliCurrentGenre = selectedGenre;
    elements.sectionsWrapper.innerHTML = '';
    elements.pageSkeleton.style.display = 'block';
    elements.sectionsWrapper.appendChild(elements.pageSkeleton);
  } else {
    bilibiliCurrentPage = page;
  }

  const defaultGenres = [
    { id: 'anime', name: 'រឿងគំនូរជីវចលជប៉ុន (Japanese Anime)' },
    { id: 'donghua', name: 'រឿងគំនូរជីវចលចិន (Chinese Donghua)' },
    { id: 'movie', name: 'ភាពយន្ត Anime (Anime Movies)' },
    { id: 'drama', name: 'រឿងភាគទូរទស្សន៍ (TV Dramas)' },
    { id: 'doc', name: 'ភាពយន្តឯកសារ (Documentaries)' }
  ];

  try {
    let genres = defaultGenres;
    try {
      const gRes = await fetch('/api/bilibili/genres');
      if (gRes.ok) {
        const gData = await gRes.json();
        if (gData.genres && gData.genres.length > 0) genres = gData.genres;
      }
    } catch (e) {}

    let items = [];
    let totalItems = 0;
    let hasMore = false;
    try {
      const itRes = await fetch(`/api/bilibili/category/${encodeURIComponent(bilibiliCurrentGenre)}?page=${bilibiliCurrentPage}`);
      if (itRes.ok) {
        const itData = await itRes.json();
        items = itData.items || [];
        bilibiliTotalPages = itData.pages || 1;
        totalItems = itData.total || items.length;
        hasMore = itData.has_more || (bilibiliCurrentPage < bilibiliTotalPages);
      }
    } catch (e) {}

    elements.pageSkeleton.style.display = 'none';

    if (!append) {
      const sectionEl = document.createElement('section');
      sectionEl.className = 'section-container';

      let chipsHtml = '<div class="genre-filter-bar">';
      genres.forEach(g => {
        const isActive = g.id === bilibiliCurrentGenre;
        chipsHtml += `<button class="genre-chip ${isActive ? 'active' : ''}" data-bili-genre="${g.id}">
          ${escapeHtml(g.name)}
        </button>`;
      });
      chipsHtml += '</div>';

      const curGenreObj = genres.find(g => g.id === bilibiliCurrentGenre);
      const genreTitle = curGenreObj ? curGenreObj.name : 'Bilibili Anime';

      sectionEl.innerHTML = `
        <div class="section-header">
          <div class="section-title-wrap">
            <h2 class="section-title">
              Bilibili • 哔哩哔哩 (${escapeHtml(genreTitle)})
              <span class="section-title-arrow">&gt;</span>
            </h2>
            <span class="section-badge" id="bilibiliCountBadge" style="background: rgba(251, 114, 153, 0.2); border-color: rgba(251, 114, 153, 0.4); color: #fb7299;">
              ${totalItems.toLocaleString()} រឿង • ទំព័រ ${bilibiliCurrentPage}/${bilibiliTotalPages}
            </span>
          </div>
        </div>

        <div style="background: linear-gradient(135deg, rgba(251, 114, 153, 0.08), rgba(244, 63, 94, 0.08)); border: 1px solid rgba(251, 114, 153, 0.25); border-radius: 12px; padding: 14px 18px; margin-bottom: 20px;">
          <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;">
            <div style="display: flex; align-items: center; gap: 8px;">
              <span class="material-symbols-outlined" style="color: #fb7299; font-size: 20px;">smart_display</span>
              <strong style="color: #fff; font-size: 14px;">ទាញយកដោយផ្ទាល់តាមរយៈ Link Bilibili ឬ BVID</strong>
            </div>
            <span style="font-size: 11.5px; background: rgba(251, 114, 153, 0.2); color: #fb7299; padding: 2px 8px; border-radius: 4px; border: 1px solid rgba(251, 114, 153, 0.35);">
              1080P Full HD + គ្រប់ភាគ
            </span>
          </div>
          <div style="display: flex; gap: 10px; margin-bottom: 8px;">
            <input type="text" id="bilibiliDirectInput" placeholder="បិទភ្ជាប់ Link Bilibili (ឧទាហរណ៍៖ https://www.bilibili.com/bangumi/play/ss28002 ឬ BV1xx411c7mD)..." style="flex: 1; background: #151a26; border: 1px solid #293248; border-radius: 8px; padding: 10px 14px; color: #fff; font-size: 13px; outline: none;" />
            <button id="bilibiliDirectBtn" class="btn btn-primary" style="background: linear-gradient(135deg, #fb7299, #f43f5e); border: none; padding: 0 18px; font-weight: 600; cursor: pointer; border-radius: 8px; display: flex; align-items: center; gap: 6px; white-space: nowrap;">
              <span class="material-symbols-outlined">bolt</span>
              <span>វិភាគ & ទាញយក</span>
            </button>
          </div>
          <p style="font-size: 12px; color: #94a3b8; margin: 0; line-height: 1.5;">
            អ្នកអាចបិទភ្ជាប់ BVID (ឧទាហរណ៍: <code>BV1xx411c7mD</code>) ឬតំណភ្ជាប់ Bangumi ពី <strong>bilibili.com</strong> / <strong>bilibili.tv</strong> ដើម្បីទាញយកគ្រប់ភាគ 1080P FHD!
          </p>
        </div>

        ${chipsHtml}
        <div class="load-more-wrap" id="bilibiliLoadMoreWrap" style="${hasMore ? '' : 'display:none;'}">
          <button class="btn-load-more bilibili-btn" id="btnBilibiliLoadMore" style="background: linear-gradient(135deg, rgba(251, 114, 153, 0.2), rgba(244, 63, 94, 0.2)); border: 1px solid rgba(251, 114, 153, 0.4); color: #fb7299;">
            <span class="material-symbols-outlined">download_for_offline</span>
            <span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${bilibiliCurrentPage + 1})</span>
          </button>
        </div>
      `;

      elements.sectionsWrapper.appendChild(sectionEl);

      const directInput = sectionEl.querySelector('#bilibiliDirectInput');
      const directBtn = sectionEl.querySelector('#bilibiliDirectBtn');
      if (directBtn && directInput) {
        const doDirect = () => {
          const u = directInput.value.trim();
          if (u) {
            elements.searchInput.value = u;
            executeSearch();
          }
        };
        directBtn.addEventListener('click', doDirect);
        directInput.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') doDirect();
        });
      }

      sectionEl.querySelectorAll('.genre-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          loadBilibiliSection(btn.dataset.biliGenre, 1, false);
        });
      });

      const loadMoreBtn = sectionEl.querySelector('#btnBilibiliLoadMore');
      if (loadMoreBtn) {
        loadMoreBtn.addEventListener('click', () => {
          loadMoreBtn.disabled = true;
          loadMoreBtn.innerHTML = `<span>កំពុងទាញយក...</span>`;
          loadBilibiliSection(bilibiliCurrentGenre, bilibiliCurrentPage + 1, true);
        });
      }

      const gridEl = sectionEl.querySelector('#bilibiliGrid');
      items.forEach(video => {
        video.platform = 'bilibili';
        const card = createDramaCard(video);
        gridEl.appendChild(card);
      });
    } else {
      const gridEl = document.getElementById('bilibiliGrid');
      if (gridEl) {
        items.forEach(video => {
          video.platform = 'bilibili';
          const card = createDramaCard(video);
          gridEl.appendChild(card);
        });
      }

      const badge = document.getElementById('bilibiliCountBadge');
      if (badge && gridEl) {
        const totalCards = gridEl.querySelectorAll('.drama-card').length;
        badge.textContent = `${totalItems.toLocaleString()} រឿង • បានផ្ទុក ${totalCards} រឿង • ទំព័រ ${bilibiliCurrentPage}/${bilibiliTotalPages}`;
      }

      const loadMoreWrap = document.getElementById('bilibiliLoadMoreWrap');
      const loadMoreBtn = document.getElementById('btnBilibiliLoadMore');
      if (loadMoreWrap && loadMoreBtn) {
        if (hasMore) {
          loadMoreWrap.style.display = 'flex';
          loadMoreBtn.disabled = false;
          loadMoreBtn.innerHTML = `<span class="material-symbols-outlined">download_for_offline</span><span>ទាញយក និងបង្ហាញរឿងបន្ថែមទៀត (ទំព័រ ${bilibiliCurrentPage + 1})</span>`;
        } else {
          loadMoreWrap.style.display = 'none';
        }
      }
    }
  } catch (err) {
    elements.pageSkeleton.style.display = 'none';
    showToast(`Error loading Bilibili: ${err.message}`, 'error');
  }
}

// ─── Rendering Showcase Sections ───────────────────────────────────────────

function renderSections(sections, append = false) {
  if (!append) {
    elements.sectionsWrapper.innerHTML = '';
  }

  sections.forEach((sec, idx) => {
    if (!sec.videos || sec.videos.length === 0) return;

    const sectionEl = document.createElement('section');
    sectionEl.className = 'section-container';

    sectionEl.innerHTML = `
      <div class="section-header">
        <div class="section-title-wrap">
          <h2 class="section-title">
            ${escapeHtml(sec.tab_name)}
            <span class="section-title-arrow">&gt;</span>
          </h2>
          <span class="section-badge">${sec.videos.length} រឿង</span>
        </div>
      </div>
      <div class="drama-grid" id="grid_${idx}"></div>
    `;

    elements.sectionsWrapper.appendChild(sectionEl);
    const gridEl = sectionEl.querySelector(`#grid_${idx}`);

    sec.videos.forEach(video => {
      const card = createDramaCard(video);
      gridEl.appendChild(card);
    });
  });

  if (window.lucide) window.lucide.createIcons();
}

// ─── Create Unified Modern Drama Card ──────────────────────────────────────

function createDramaCard(video) {
  const card = document.createElement('div');
  card.className = 'drama-card';
  card.tabIndex = 0;

  const isYouku = (video.platform === 'youku') || (video.series_id && (String(video.series_id).includes('youku.com') || String(video.series_id).includes('youku.tv') || String(video.series_id).startsWith('youku_')));
  const isBilibili = (video.platform === 'bilibili') || (video.series_id && (String(video.series_id).includes('bilibili.com') || String(video.series_id).includes('bilibili.tv') || String(video.series_id).startsWith('bili_') || String(video.series_id).startsWith('bilibili_')));
  const isKisskh = (video.platform === 'kisskh') || (video.series_id && String(video.series_id).includes('kisskh'));
  const isWetv = (video.platform === 'wetv') || (video.series_id && (String(video.series_id).includes('wetv.vip') || String(video.series_id).includes('v.qq.com')));
  const isDramabox = (video.platform === 'dramabox') || (video.series_id && String(video.series_id).length === 11);
  const isIqiyi = (video.platform === 'iqiyi') || (video.series_id && (String(video.series_id).includes('iqiyi.com') || String(video.series_id).includes('iq.com')));
  let platform = 'hongguo';
  if (video.platform) {
    platform = video.platform;
  } else if (isYouku) {
    platform = 'youku';
  } else if (isBilibili) {
    platform = 'bilibili';
  } else if (isKisskh) {
    platform = 'kisskh';
  } else if (isWetv) {
    platform = 'wetv';
  } else if (isIqiyi) {
    platform = 'iqiyi';
  } else if (isDramabox) {
    platform = 'dramabox';
  }

  card.classList.add(`${platform}-card`);
  card.dataset.platform = platform;

  const platformMeta = {
    youku: { name: 'Youku', icon: 'play_arrow' },
    bilibili: { name: 'Bilibili', icon: 'smart_display' },
    kisskh: { name: 'KissKH', icon: 'movie' },
    wetv: { name: 'WeTV', icon: 'live_tv' },
    iqiyi: { name: 'iQIYI', icon: 'local_movies' },
    dramabox: { name: 'DramaBox', icon: 'diamond' },
    hongguo: { name: 'Hongguo', icon: 'local_fire_department' }
  };
  const curMeta = platformMeta[platform] || { name: platform, icon: 'movie' };

  const tagsHtml = (video.tags || []).slice(0, 3).map(tag =>
    `<span class="tag-pill">${escapeHtml(tag)}</span>`
  ).join('');

  const posterUrl = video.cover || 'https://pic0.iqiyipic.com/image/20231113/8b/04/a_100476174_m_601_m44.jpg';
  let badgeText = video.badge;
  if (!badgeText) {
    if (platform === 'youku') {
      badgeText = `Youku • ${video.episode_cnt || ''} ភាគ`;
    } else if (platform === 'bilibili') {
      badgeText = `Bilibili • ${video.episode_cnt || ''} ភាគ`;
    } else if (platform === 'kisskh') {
      badgeText = `KissKH • ${video.episode_cnt || ''} ភាគ`;
    } else if (platform === 'wetv') {
      badgeText = `WeTV • ${video.episode_cnt || ''} ភាគពេញ`;
    } else if (platform === 'iqiyi') {
      badgeText = `iQIYI • ${video.episode_cnt || ''} ភាគពេញ`;
    } else if (platform === 'dramabox') {
      badgeText = `DramaBox • ${video.episode_cnt || ''} ភាគពេញ`;
    } else {
      badgeText = video.episode_cnt ? `${video.episode_cnt} ភាគពេញ` : 'គ្រប់ភាគ';
    }
  }
  let badgeClass = 'poster-badge';
  if (platform === 'youku') {
    badgeClass = 'poster-badge youku';
  } else if (platform === 'bilibili') {
    badgeClass = 'poster-badge bilibili';
  } else if (platform === 'kisskh') {
    badgeClass = 'poster-badge kisskh';
  } else if (platform === 'wetv') {
    badgeClass = 'poster-badge wetv';
  } else if (platform === 'iqiyi') {
    badgeClass = 'poster-badge iqiyi';
  } else if (platform === 'dramabox') {
    badgeClass = 'poster-badge dramabox';
  }

  card.innerHTML = `
    <div class="poster-wrap">
      <img src="${posterUrl}" alt="${escapeHtml(video.title)}" class="poster-img" loading="lazy" referrerpolicy="no-referrer" onerror="this.onerror=null;this.src='https://pic0.iqiyipic.com/image/20231113/8b/04/a_100476174_m_601_m44.jpg';" />
      <div class="poster-platform-tag ${platform}">
        <span class="material-symbols-outlined" style="font-size: 13px;">${curMeta.icon}</span>
        <span>${curMeta.name}</span>
      </div>
      <div class="poster-play-badge">
        <span class="material-symbols-outlined">play_arrow</span>
      </div>
      ${badgeText ? `<div class="${badgeClass}">${escapeHtml(badgeText)}</div>` : ''}
      <div class="card-hover-overlay">
        <button class="hover-btn-quick-dl" data-id="${video.series_id}">
          <span class="material-symbols-outlined">bolt</span>
          <span>ទាញយកទាំងអស់</span>
        </button>
        <button class="hover-btn-detail" data-id="${video.series_id}">
          <span class="material-symbols-outlined">info</span>
          <span>មើលលម្អិត</span>
        </button>
      </div>
    </div>
    <div class="card-info">
      <div class="card-title" title="${escapeHtml(video.title)}">${escapeHtml(video.title)}</div>
      <div class="card-tags">${tagsHtml}</div>
    </div>
  `;

  // Click card to open modal
  card.addEventListener('click', (e) => {
    const quickDlBtn = e.target.closest('.hover-btn-quick-dl');
    const targetId = video.series_id || video.book_id || video.drama_id || video.id || video.album_id || video.cid;
    if (quickDlBtn) {
      e.stopPropagation();
      quickDownloadSeries(targetId, platform);
      return;
    }
    openDramaModal(targetId, null, platform);
  });

  return card;
}


// ─── Search Functionality ──────────────────────────────────────────────────

async function executeSearch() {
  const query = elements.searchInput.value.trim();
  if (!query) return;

  elements.searchActionBtn.disabled = true;
  elements.searchActionBtn.innerHTML = `<span>កំពុងស្វែងរក...</span>`;

  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
    const data = await res.json();

    elements.searchActionBtn.disabled = false;
    elements.searchActionBtn.innerHTML = `<span>វិភាគ / ស្វែងរក</span><span class="material-symbols-outlined">arrow_forward</span>`;

    if (data.is_direct_drama && data.drama) {
      // Direct Link or Series ID entered -> Open Modal directly!
      openDramaModal(data.drama.series_id || data.drama.book_id, data.drama, data.platform || 'dramabox');
      showToast(`រកឃើញរឿង: ${data.drama.title}`, 'success');
      return;
    }

    // Render search results section
    elements.searchResultsSection.style.display = 'block';
    elements.searchQueryLabel.textContent = `"${query}"`;
    elements.searchResultCount.textContent = `${(data.results || []).length} រឿង`;
    elements.searchGrid.innerHTML = '';

    if (data.results && data.results.length > 0) {
      data.results.forEach(video => {
        const card = createDramaCard(video);
        elements.searchGrid.appendChild(card);
      });
      // Scroll to search results
      elements.searchResultsSection.scrollIntoView({ behavior: 'smooth' });
    } else {
      elements.searchGrid.innerHTML = `
        <div class="empty-state" style="grid-column: 1 / -1;">
          <span class="material-symbols-outlined empty-icon">search_off</span>
          <p>រកមិនឃើញរឿងដែលត្រូវនឹង "${escapeHtml(query)}" ឡើយ</p>
          <span class="empty-sub">សូមសាកល្បងបិទភ្ជាប់តំណភ្ជាប់ (URL) ពី Hongguo ឬ DramaBox ដោយផ្ទាល់</span>
        </div>`;
    }
  } catch (err) {
    elements.searchActionBtn.disabled = false;
    elements.searchActionBtn.innerHTML = `<span>វិភាគ / ស្វែងរក</span><span class="material-symbols-outlined">arrow_forward</span>`;
    showToast(`Search error: ${err.message}`, 'error');
  }
}

function closeSearchResults() {
  elements.searchResultsSection.style.display = 'none';
  elements.searchGrid.innerHTML = '';
}

function focusSearch() {
  elements.searchInput.focus();
  elements.searchInput.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

// ─── Drama Detail & Batch Download Modal ────────────────────────────────────

async function openDramaModal(seriesId, preloadedData = null, platform = null) {
  elements.dramaModal.style.display = 'flex';
  state.selectedEpisodes.clear();

  let drama = preloadedData;
  if (!drama) {
    try {
      const qParam = platform ? `?platform=${platform}` : '';
      const endpoint = `/api/drama/${encodeURIComponent(seriesId)}${qParam}`;
      const res = await fetch(endpoint);
      if (!res.ok) throw new Error('Failed to load drama details');
      drama = await res.json();
    } catch (err) {
      showToast(`Error: ${err.message}`, 'error');
      closeDramaModal();
      return;
    }
  }

  const isYouku = (drama && drama.platform === 'youku') || (platform === 'youku') || (seriesId && (String(seriesId).includes('youku.com') || String(seriesId).includes('youku.tv') || String(seriesId).startsWith('youku_')));
  const isBilibili = (drama && drama.platform === 'bilibili') || (platform === 'bilibili') || (seriesId && (String(seriesId).includes('bilibili.com') || String(seriesId).includes('bilibili.tv') || String(seriesId).startsWith('bili_') || String(seriesId).startsWith('bilibili_')));
  const isKisskh = !isYouku && !isBilibili && ((drama && drama.platform === 'kisskh') || (platform === 'kisskh') || (seriesId && (String(seriesId).includes('kisskh') || (!isNaN(seriesId) && String(seriesId).trim().length <= 6))));
  const isWetv = !isYouku && !isBilibili && !isKisskh && ((drama.platform === 'wetv') || (platform === 'wetv') || (seriesId && (String(seriesId).includes('wetv.vip') || String(seriesId).includes('v.qq.com'))));
  const isIq = !isYouku && !isBilibili && !isKisskh && ((drama.platform === 'iqiyi') || (platform === 'iqiyi') || (seriesId && (String(seriesId).includes('iqiyi.com') || String(seriesId).includes('iq.com'))));
  const isDb = !isYouku && !isBilibili && !isKisskh && !isWetv && !isIq && ((drama.platform === 'dramabox') || (platform === 'dramabox') || (String(seriesId).length === 11));
  if (isYouku) {
    drama.platform = 'youku';
  } else if (isBilibili) {
    drama.platform = 'bilibili';
  } else if (isKisskh) {
    drama.platform = 'kisskh';
  } else if (isWetv) {
    drama.platform = 'wetv';
  } else if (isIq) {
    drama.platform = 'iqiyi';
  } else if (isDb) {
    drama.platform = 'dramabox';
  } else {
    drama.platform = 'hongguo';
  }
  state.activeDrama = drama;

  elements.modalCover.src = drama.cover || 'https://via.placeholder.com/300x420';
  elements.modalBadge.textContent = drama.badge || `${drama.episode_count || (drama.episodes || []).length} ភាគពេញ`;
  elements.modalTitle.textContent = drama.title;
  elements.modalEpCountBadge.textContent = `${drama.episode_count || (drama.episodes || []).length} ភាគសរុប`;
  elements.modalIntro.textContent = drama.intro || 'មិនមានការពិពណ៌នាឡើយ។';

  if (elements.modalPlatformBadge) {
    if (isYouku) {
      elements.modalPlatformBadge.textContent = 'Youku';
      elements.modalPlatformBadge.className = 'meta-pill platform youku';
      document.getElementById('modalVipBadge').textContent = 'Youku 1080P Full HD • ដោះសោ 100%';
    } else if (isBilibili) {
      elements.modalPlatformBadge.textContent = 'Bilibili';
      elements.modalPlatformBadge.className = 'meta-pill platform bilibili';
      document.getElementById('modalVipBadge').textContent = 'Bilibili Anime/Donghua 1080P Full HD';
    } else if (isKisskh) {
      elements.modalPlatformBadge.textContent = 'KissKH';
      elements.modalPlatformBadge.className = 'meta-pill platform kisskh';
      document.getElementById('modalVipBadge').textContent = 'KissKH 1080P/720P HD + Subtitle (ខ្មែរ/EN)';
    } else if (isWetv) {
      elements.modalPlatformBadge.textContent = 'WeTV';
      elements.modalPlatformBadge.className = 'meta-pill platform wetv';
      document.getElementById('modalVipBadge').textContent = 'WeTV & Tencent 1080P Full HD';
    } else if (isIq) {
      elements.modalPlatformBadge.textContent = 'iQIYI';
      elements.modalPlatformBadge.className = 'meta-pill platform iqiyi';
      document.getElementById('modalVipBadge').textContent = 'iQIYI Stream Extractor';
    } else if (isDb) {
      elements.modalPlatformBadge.textContent = 'DramaBox';
      elements.modalPlatformBadge.className = 'meta-pill platform dramabox';
      const unl = drama.unlocked_count !== undefined ? drama.unlocked_count : (drama.episodes || []).filter(e => e.unlocked).length;
      document.getElementById('modalVipBadge').textContent = `ឥតគិតថ្លៃ: ${unl} ភាគ`;
    } else {
      elements.modalPlatformBadge.textContent = 'Hongguo';
      elements.modalPlatformBadge.className = 'meta-pill platform hongguo';
      document.getElementById('modalVipBadge').textContent = 'ដោះសោគ្រប់ភាគទាំងអស់ 100%';
    }
  }

  elements.btnDownloadAllSub.textContent = `ទាញយកគ្រប់ ${drama.episode_count || (drama.episodes || []).length} ភាគក្នុងពេលតែមួយ`;

  // Render Tags
  elements.modalTags.innerHTML = (drama.tags || []).map(t =>
    `<span class="meta-pill">${escapeHtml(t)}</span>`
  ).join('');

  // Update Save Folder Location Display
  if (elements.modalFolderDisplay) {
    elements.modalFolderDisplay.textContent = state.downloadDir || 'D:\\...';
  }

  // Render Episode Tiles Grid
  renderEpisodeTiles(drama.episodes || [], isDb);
  selectAllEpisodes(true); // Default: select all unlocked episodes for 1-click download
}

function closeDramaModal() {
  elements.dramaModal.style.display = 'none';
  state.activeDrama = null;
  state.selectedEpisodes.clear();
}

function renderEpisodeTiles(episodes, isDramaBox = false) {
  elements.modalEpisodeGrid.innerHTML = '';

  episodes.forEach(ep => {
    const tile = document.createElement('div');
    const isUnlocked = isDramaBox ? Boolean(ep.unlocked) : true;
    const tileClass = isDramaBox
      ? (isUnlocked ? 'ep-tile unlocked-free' : 'ep-tile locked')
      : (ep.is_express ? 'ep-tile express' : (ep.is_vip ? 'ep-tile vip' : 'ep-tile free'));

    tile.className = tileClass;
    tile.dataset.index = ep.index;
    tile.dataset.unlocked = isUnlocked ? '1' : '0';

    const epLabel = isDramaBox
      ? (isUnlocked ? 'ឥតគិតថ្លៃ' : '<span class="material-symbols-outlined ep-lock-icon">lock</span> ជាប់សោរ')
      : (ep.is_express ? 'Express ពិសេស' : (ep.is_vip ? 'VIP ពេញលេញ' : 'ឥតគិតថ្លៃ'));

    const epDispNum = ep.display_index || (ep.index + 1);

    tile.innerHTML = `
      <span class="ep-number">EP ${String(epDispNum).padStart(2, '0')}</span>
      <span class="ep-tag">${epLabel}</span>
      ${(ep.video_url || !isDramaBox) ? `
      <button class="ep-preview-btn" title="មើល Preview">
        <span class="material-symbols-outlined">play_arrow</span>
      </button>` : ''}
    `;

    // Click tile to toggle selection
    tile.addEventListener('click', (e) => {
      const previewBtn = e.target.closest('.ep-preview-btn');
      if (previewBtn) {
        e.stopPropagation();
        previewEpisode(ep);
        return;
      }

      if (state.selectedEpisodes.has(ep.index)) {
        state.selectedEpisodes.delete(ep.index);
        tile.classList.remove('selected');
      } else {
        state.selectedEpisodes.add(ep.index);
        tile.classList.add('selected');
      }
      updateSelectionCounter();
    });

    elements.modalEpisodeGrid.appendChild(tile);
  });

  if (window.lucide) window.lucide.createIcons();
}

function selectAllEpisodes(select) {
  if (!state.activeDrama || !state.activeDrama.episodes) return;
  const tiles = elements.modalEpisodeGrid.querySelectorAll('.ep-tile');
  const isDb = state.activeDrama.platform === 'dramabox';

  tiles.forEach(tile => {
    const idx = parseInt(tile.dataset.index, 10);
    const isUnlocked = tile.dataset.unlocked !== '0';
    if (select) {
      if (!isDb || isUnlocked) {
        state.selectedEpisodes.add(idx);
        tile.classList.add('selected');
      }
    } else {
      state.selectedEpisodes.delete(idx);
      tile.classList.remove('selected');
    }
  });

  updateSelectionCounter();
}

function selectRangeEpisodes(start, end) {
  if (!state.activeDrama || !state.activeDrama.episodes) return;
  state.selectedEpisodes.clear();
  const tiles = elements.modalEpisodeGrid.querySelectorAll('.ep-tile');

  tiles.forEach(tile => {
    const idx = parseInt(tile.dataset.index, 10);
    if (idx >= start && idx <= end) {
      state.selectedEpisodes.add(idx);
      tile.classList.add('selected');
    } else {
      tile.classList.remove('selected');
    }
  });

  updateSelectionCounter();
}

function updateSelectionCounter() {
  const total = (state.activeDrama && state.activeDrama.episodes) ? state.activeDrama.episodes.length : 0;
  const count = state.selectedEpisodes.size;
  elements.selectedCountText.textContent = count;
  elements.episodeSelectedStat.textContent = `បានជ្រើស ${count} / ${total} ភាគ`;
}

// ─── Batch Download Execution ──────────────────────────────────────────────

async function quickDownloadSeries(seriesId, platform = 'hongguo') {
  if (!seriesId || seriesId === 'undefined' || seriesId === 'null') {
    showToast('មិនអាចរកឃើញលេខសម្គាល់រឿងឡើយ (Invalid ID)', 'error');
    return;
  }
  try {
    showToast('កំពុងចាប់ផ្តើមទាញយកគ្រប់ភាគ...', 'info');
    const res = await fetch('/api/download/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        series_id: String(seriesId),
        platform: platform,
        workers: 4
      })
    });
    const result = await res.json();
    if (!res.ok) throw new Error(result.detail || 'Download failed');

    showToast(`បានបញ្ចូល ${result.task_ids.length} ភាគទៅក្នុងបញ្ជីទាញយក!`, 'success');
    toggleDownloadDrawer(true);
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  }
}

const IS_REMOTE_SITE = !['127.0.0.1', 'localhost'].includes(window.location.hostname);

async function triggerDirectDeviceDownload(seriesId, platform, epIndices) {
  const stRes = await fetch('/api/license/status');
  const st = await stRes.json();
  if (!st.licensed) {
    showToast('សូមទទួល Free Trial 3 ថ្ងៃ ឬ ស្កេន Bakong KHQR ដើម្បីដោះសោរមុនទាញយក!', 'error');
    openLicenseModal('aba');
    return;
  }
  const list = (epIndices && epIndices.length) ? epIndices : [1];
  showToast(`កំពុងទាញយក ${list.length} ភាគផ្ទាល់ទៅកាន់ទូរស័ព្ទ/កុំព្យូទ័ររបស់អ្នក...`, 'success');
  list.forEach((epIdx, i) => {
    setTimeout(() => {
      const url = `/api/download/direct?series_id=${encodeURIComponent(String(seriesId))}&ep_index=${encodeURIComponent(String(epIdx))}&platform=${encodeURIComponent(platform)}`;
      const a = document.createElement('a');
      a.href = url;
      a.download = `EP_${epIdx}.mp4`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }, i * 850);
  });
}

async function startDownloadAllCurrentDrama() {
  if (!state.activeDrama) return;
  const seriesId = state.activeDrama.series_id || state.activeDrama.book_id || state.activeDrama.drama_id || state.activeDrama.id || state.activeDrama.album_id || state.activeDrama.cid;
  if (!seriesId || seriesId === 'undefined' || seriesId === 'null') {
    showToast('មិនអាចរកឃើញលេខសម្គាល់រឿងឡើយ (Invalid ID)', 'error');
    return;
  }
  const platform = state.activeDrama.platform || 'hongguo';
  const workers = parseInt(elements.workerSelect.value, 10) || 4;

  const isDb = platform === 'dramabox';
  let epIndices = null;
  if (isDb && state.activeDrama.episodes) {
    epIndices = state.activeDrama.episodes.filter(e => e.unlocked).map(e => e.index);
  } else if (state.activeDrama.episodes) {
    epIndices = state.activeDrama.episodes.map(e => e.index);
  }

  if (IS_REMOTE_SITE) {
    closeDramaModal();
    await triggerDirectDeviceDownload(seriesId, platform, epIndices);
    return;
  }

  try {
    showToast(`ចាប់ផ្តើមទាញយក...`, 'info');
    const res = await fetch('/api/download/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        series_id: String(seriesId),
        platform: platform,
        episodes: epIndices,
        workers: workers,
        download_dir: state.downloadDir || undefined
      })
    });
    const result = await res.json();
    if (!res.ok) throw new Error(result.detail || 'Download failed');

    closeDramaModal();
    showToast(`បានបញ្ចូល ${result.task_ids.length} ភាគក្នុងបញ្ជីទាញយកជោគជ័យ!`, 'success');
    toggleDownloadDrawer(true);
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  }
}

async function startDownloadSelectedCurrentDrama() {
  if (!state.activeDrama) return;
  if (state.selectedEpisodes.size === 0) {
    showToast('សូមជ្រើសរើសភាគយ៉ាងហោចណាស់ ១ ភាគដើម្បីទាញយក', 'info');
    return;
  }

  const seriesId = state.activeDrama.series_id || state.activeDrama.book_id || state.activeDrama.drama_id || state.activeDrama.id || state.activeDrama.album_id || state.activeDrama.cid;
  if (!seriesId || seriesId === 'undefined' || seriesId === 'null') {
    showToast('មិនអាចរកឃើញលេខសម្គាល់រឿងឡើយ (Invalid ID)', 'error');
    return;
  }
  const platform = state.activeDrama.platform || 'hongguo';
  const selectedList = Array.from(state.selectedEpisodes).sort((a, b) => a - b);
  const workers = parseInt(elements.workerSelect.value, 10) || 4;

  if (IS_REMOTE_SITE) {
    closeDramaModal();
    await triggerDirectDeviceDownload(seriesId, platform, selectedList);
    return;
  }

  try {
    showToast(`ចាប់ផ្តើមទាញយក ${selectedList.length} ភាគដែលបានជ្រើស...`, 'info');
    const res = await fetch('/api/download/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        series_id: String(seriesId),
        platform: platform,
        episodes: selectedList,
        workers: workers,
        download_dir: state.downloadDir || undefined
      })
    });
    const result = await res.json();
    if (!res.ok) throw new Error(result.detail || 'Download failed');

    closeDramaModal();
    showToast(`បានបញ្ចូល ${result.task_ids.length} ភាគក្នុងបញ្ជីទាញយក!`, 'success');
    toggleDownloadDrawer(true);
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  }
}


// ─── In-App Video Preview & Subtitle System ──────────────────────────────────

async function previewEpisode(ep) {
  if (!state.activeDrama) return;
  state.currentPreviewEpisode = ep;
  showToast(`កំពុងទាញយក Link វីដេអូ EP ${ep.index}...`, 'info');

  try {
    const sId = encodeURIComponent(state.activeDrama.series_id || state.activeDrama.book_id || '');
    const vId = encodeURIComponent(ep.vid || ep.chapter_id || ep.index);
    const plat = encodeURIComponent(state.activeDrama.platform || 'hongguo');
    const sTitle = encodeURIComponent(state.activeDrama.title || '');
    const epTitle = encodeURIComponent(ep.title || '');
    const epIdx = encodeURIComponent(ep.index || '');
    const res = await fetch(`/api/stream/${sId}/${vId}?platform=${plat}&series_title=${sTitle}&title=${epTitle}&index=${epIdx}`);
    const data = await res.json();
    if (!res.ok || !data.main_url) throw new Error('Video stream unavailable');

    elements.playerTitle.textContent = `${state.activeDrama.title} - EP ${ep.index}`;
    elements.videoPlayer.src = data.main_url;
    elements.playerModal.style.display = 'flex';
    elements.videoPlayer.play();

    // Load available subtitles for this episode
    loadEpisodeSubtitles(ep);
  } catch (err) {
    showToast(`Preview failed: ${err.message}`, 'error');
  }
}

async function loadEpisodeSubtitles(ep) {
  const badge = document.getElementById('playerSubBadge');
  const select = document.getElementById('playerSubSelect');
  const video = elements.videoPlayer;

  if (!badge || !select) return;

  // Clear existing tracks from video element
  const existingTracks = video.querySelectorAll('track');
  existingTracks.forEach(t => t.remove());

  select.innerHTML = '<option value="off">បិទ (Off)</option>';
  badge.textContent = 'ស្កេន Subtitle...';
  badge.className = 'badge-sub-status';

  try {
    const title = state.activeDrama.title || 'Drama';
    const folder = `${elements.drawerFolderPath?.textContent || 'downloads'}\\${title}`.replace(/[\\/]+/g, '\\');
    const epNum = String(ep.index).padStart(2, '0');
    const baseName = `${title}_EP${epNum}`;

    const res = await fetch(`/api/subtitles/list?folder=${encodeURIComponent(folder)}&base_name=${encodeURIComponent(baseName)}`);
    const data = await res.json();
    const subs = data.subtitles || [];
    state.currentSubtitles = subs;

    let hasKhmer = false;
    let kmTrackPath = '';

    subs.forEach(s => {
      const opt = document.createElement('option');
      opt.value = s.path;
      opt.textContent = `${s.label} (${s.format.toUpperCase()})`;
      select.appendChild(opt);

      // Create <track> element in video
      const track = document.createElement('track');
      track.kind = 'subtitles';
      track.label = s.label;
      track.srclang = s.is_km ? 'km' : (s.label.includes('English') ? 'en' : 'zh');
      track.src = `/api/subtitles/track?path=${encodeURIComponent(s.path)}`;
      if (s.is_km && s.format === 'vtt') {
        track.default = true;
        hasKhmer = true;
        kmTrackPath = s.path;
      }
      video.appendChild(track);
    });

    if (hasKhmer) {
      badge.textContent = 'ភាសាខ្មែរ (Khmer) ✓';
      badge.className = 'badge-sub-status ready';
      select.value = kmTrackPath;
      setTimeout(() => switchPlayerSubtitle(kmTrackPath), 300);
    } else if (subs.length > 0) {
      badge.textContent = `${subs.length} Subtitles រួចរាល់`;
      badge.className = 'badge-sub-status ready';
    } else {
      badge.textContent = 'គ្មាន Subtitle នៅឡើយ';
      badge.className = 'badge-sub-status';
    }
  } catch (err) {
    console.error('Error loading subtitles:', err);
    badge.textContent = 'គ្មាន Subtitle';
  }
}

function switchPlayerSubtitle(trackPath) {
  const video = elements.videoPlayer;
  const tracks = video.textTracks;
  if (!tracks) return;

  for (let i = 0; i < tracks.length; i++) {
    const track = tracks[i];
    if (trackPath === 'off') {
      track.mode = 'disabled';
    } else {
      const selectedOpt = document.getElementById('playerSubSelect')?.selectedOptions[0];
      const selectedLabel = selectedOpt ? selectedOpt.textContent.split(' ')[0] : '';
      if (track.label && track.label.includes(selectedLabel)) {
        track.mode = 'showing';
      } else {
        track.mode = 'hidden';
      }
    }
  }
}

async function autoExtractCurrentPlayerSub() {
  const ep = state.currentPreviewEpisode;
  if (!ep || !state.activeDrama) return;

  const btn = document.getElementById('btnPlayerExtractSub');
  const badge = document.getElementById('playerSubBadge');
  const origHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="material-symbols-outlined spinning">sync</span> <span>កំពុងបកប្រែជាភាសាខ្មែរ...</span>';
  badge.textContent = 'កំពុងបកប្រែជាភាសាខ្មែរ...';
  badge.className = 'badge-sub-status translating';

  try {
    const title = state.activeDrama.title || 'Drama';
    const folder = `${elements.drawerFolderPath?.textContent || 'downloads'}\\${title}`.replace(/[\\/]+/g, '\\');
    const epNum = String(ep.index).padStart(2, '0');
    const baseName = `${title}_EP${epNum}`;
    let videoUrl = ep.play_url || '';
    if (!videoUrl && state.activeDrama.platform === 'wetv') {
      videoUrl = `https://wetv.vip/play/${state.activeDrama.series_id}/${ep.vid}`;
    }

    showToast(`កំពុងទាញយក & បកប្រែ Subtitle ខ្មែរ EP ${ep.index}...`, 'info');

    const res = await fetch('/api/subtitles/auto', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        video_url: videoUrl,
        folder: folder,
        base_name: baseName,
        target_lang: 'km'
      })
    });

    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Subtitle extraction failed');
    }

    showToast(`បានបកប្រែ Subtitle ខ្មែរ EP ${ep.index} ជោគជ័យ ១០០% ✓`, 'success');
    await loadEpisodeSubtitles(ep);
  } catch (err) {
    showToast(`មិនអាចទាញយក Subtitle បានទេ: ${err.message}`, 'error');
    badge.textContent = 'បរាជ័យ';
    badge.className = 'badge-sub-status';
  } finally {
    btn.disabled = false;
    btn.innerHTML = origHtml;
  }
}

function downloadCurrentSrt() {
  const select = document.getElementById('playerSubSelect');
  const val = select ? select.value : 'off';
  if (!val || val === 'off') {
    const km = (state.currentSubtitles || []).find(s => s.is_km && s.format === 'srt') || (state.currentSubtitles || []).find(s => s.format === 'srt');
    if (km) {
      window.open(`/api/subtitles/download?path=${encodeURIComponent(km.path)}`, '_blank');
      return;
    }
    showToast('សូមចុច "បង្កើត Subtitle ខ្មែរ" ជាមុនសិន!', 'warning');
    return;
  }

  let srtPath = val;
  if (srtPath.endsWith('.vtt')) {
    srtPath = srtPath.replace(/\.vtt$/, '.srt');
  }
  window.open(`/api/subtitles/download?path=${encodeURIComponent(srtPath)}`, '_blank');
}

function closePlayerModal() {
  elements.videoPlayer.pause();
  elements.videoPlayer.src = '';
  const tracks = elements.videoPlayer.querySelectorAll('track');
  tracks.forEach(t => t.remove());
  elements.playerModal.style.display = 'none';
}

// ─── Batch Drama Subtitle Translation ───────────────────────────────────────

async function batchExtractDramaSubtitles() {
  if (!state.activeDrama) return;
  const drama = state.activeDrama;
  const sTitle = drama.title || 'Drama';
  const folder = elements.drawerFolderPath?.textContent || 'downloads';
  const selectedIndices = Array.from(state.selectedEpisodes);

  const confirmMsg = selectedIndices.length > 0
    ? `តើអ្នកចង់ទាញយក និង បកប្រែ Subtitle ខ្មែរសម្រាប់ ${selectedIndices.length} ភាគដែលបានជ្រើសរើសមែនទេ?`
    : `តើអ្នកចង់ទាញយក និង បកប្រែ Subtitle ខ្មែរគ្រប់ភាគទាំងអស់នៃរឿង "${sTitle}" មែនទេ?`;

  if (!confirm(confirmMsg)) return;

  showToast(`បានចាប់ផ្តើមដំណើរការបកប្រែ Subtitle ខ្មែរ...`, 'info');

  try {
    const res = await fetch('/api/subtitles/batch-drama', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        series_id: drama.series_id || drama.book_id || '',
        platform: drama.platform || 'wetv',
        folder: folder,
        episodes: selectedIndices.length > 0 ? selectedIndices : null
      })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Failed to start batch subtitle');
    showToast(`កំពុងដំណើរការទាញយក Subtitle ខ្មែរក្នុង Background!`, 'success');
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  }
}

// ─── Khmer AI Subtitle Studio Modal Controls ────────────────────────────────

function openSubtitleStudioModal() {
  const modal = document.getElementById('subtitleStudioModal');
  if (modal) {
    modal.style.display = 'flex';
    if (state.activeDrama) {
      const title = state.activeDrama.title || 'Drama';
      const baseInput = document.getElementById('subBaseNameInput');
      if (baseInput && !baseInput.value) {
        baseInput.value = `${title}_EP01`;
      }
    }
  }
}

function closeSubtitleStudioModal() {
  const modal = document.getElementById('subtitleStudioModal');
  if (modal) modal.style.display = 'none';
}

function switchSubStudioTab(tab) {
  const btns = document.querySelectorAll('.sub-tab-btn');
  btns.forEach(b => {
    b.classList.toggle('active', b.dataset.subtab === tab);
  });

  const tabUrl = document.getElementById('subTabUrl');
  const tabFile = document.getElementById('subTabFile');
  const tabEmbed = document.getElementById('subTabEmbed');
  const tabDub = document.getElementById('subTabDub');

  if (tabUrl) tabUrl.classList.toggle('active', tab === 'url');
  if (tabFile) tabFile.classList.toggle('active', tab === 'file');
  if (tabEmbed) tabEmbed.classList.toggle('active', tab === 'embed');
  if (tabDub) tabDub.classList.toggle('active', tab === 'dub');
}

function openDubbingForActiveDrama() {
  if (!state.activeDrama) return;
  openSubtitleStudioModal();
  switchSubStudioTab('dub');

  const title = state.activeDrama.title || 'Drama';
  const folder = `${elements.drawerFolderPath?.textContent || 'downloads'}\\${title}`.replace(/[\\/]+/g, '\\');
  const mp4Input = document.getElementById('dubMp4PathInput');
  const srtInput = document.getElementById('dubSrtPathInput');

  if (mp4Input && !mp4Input.value) {
    mp4Input.value = `${folder}\\${title}_EP01.mp4`;
  }
  if (srtInput && !srtInput.value) {
    srtInput.value = `${folder}\\${title}_EP01.km.srt`;
  }
}

async function triggerDubbingFromStudio() {
  const mp4Input = document.getElementById('dubMp4PathInput');
  const srtInput = document.getElementById('dubSrtPathInput');
  const voiceSelect = document.getElementById('dubVoiceSelect');
  const duckingSelect = document.getElementById('dubDuckingSelect');
  const dualCheck = document.getElementById('dubDualAudioCheck');

  const mp4Path = mp4Input ? mp4Input.value.trim() : '';
  const srtPath = srtInput ? srtInput.value.trim() : '';
  const voice = voiceSelect ? voiceSelect.value : 'female';
  const bgVol = duckingSelect ? parseFloat(duckingSelect.value) : 0.20;
  const dual = dualCheck ? dualCheck.checked : true;

  if (!mp4Path || !srtPath) {
    showToast('សូមបញ្ចូលផ្លូវឯកសារ MP4 និង Subtitle ខ្មែរ (.km.srt)!', 'warning');
    return;
  }

  showSubProgress(true, 'កំពុងចាប់ផ្តើមដំណើរការ Dubbing សំឡេងខ្មែរ AI...', 5);
  showToast('បានចាប់ផ្តើមបញ្ចូលសំឡេងនិយាយខ្មែរ AI...', 'info');

  try {
    const res = await fetch('/api/dubbing/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        video_path: mp4Path,
        srt_path: srtPath,
        voice: voice,
        bg_volume: bgVol,
        voice_volume: 1.25,
        dual_audio: dual
      })
    });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.detail || 'Dubbing failed');

    showSubProgress(true, `បានបង្កើតវីដេអូនិយាយខ្មែរជោគជ័យ ១០០% ✓`, 100);
    showToast(`វីដេអូនិយាយខ្មែរត្រូវបានបង្កើតជោគជ័យ!`, 'success');
  } catch (err) {
    showSubProgress(true, `បរាជ័យ: ${err.message}`, 0);
    showToast(`Error: ${err.message}`, 'error');
  }
}

async function triggerPlayerDubbing() {
  const ep = state.currentPreviewEpisode;
  if (!ep || !state.activeDrama) return;

  const title = state.activeDrama.title || 'Drama';
  const folder = `${elements.drawerFolderPath?.textContent || 'downloads'}\\${title}`.replace(/[\\/]+/g, '\\');
  const epNum = String(ep.index).padStart(2, '0');
  const baseName = `${title}_EP${epNum}`;
  const mp4Path = `${folder}\\${baseName}.mp4`;

  let videoUrl = ep.play_url || '';
  if (!videoUrl && state.activeDrama.platform === 'wetv') {
    videoUrl = `https://wetv.vip/play/${state.activeDrama.series_id}/${ep.vid}`;
  }

  const btn = document.getElementById('btnPlayerDubbing');
  const origHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="material-symbols-outlined spinning">sync</span> <span>កំពុង Dubbing...</span>';

  showToast(`កំពុងដំណើរការបញ្ចូលសំឡេងនិយាយខ្មែរ EP ${ep.index}...`, 'info');

  try {
    const res = await fetch('/api/dubbing/auto-episode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        video_path: mp4Path,
        video_url: videoUrl,
        folder: folder,
        base_name: baseName,
        voice: 'female'
      })
    });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.detail || 'Auto dubbing failed');

    showToast(`បានបង្កើតវីដេអូនិយាយខ្មែរ EP ${ep.index} ជោគជ័យ ១០០% ✓`, 'success');
  } catch (err) {
    showToast(`Dubbing Error: ${err.message}`, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = origHtml;
  }
}

async function triggerAutoExtractSub() {
  const urlInput = document.getElementById('subVideoUrlInput');
  const baseInput = document.getElementById('subBaseNameInput');
  const langSelect = document.getElementById('subTargetLangSelect');
  const embedCheck = document.getElementById('subAutoEmbedCheck');

  const videoUrl = urlInput ? urlInput.value.trim() : '';
  const baseName = baseInput ? baseInput.value.trim() : 'Video_Sub';
  const targetLang = langSelect ? langSelect.value : 'km';
  const embed = embedCheck ? embedCheck.checked : false;

  if (!videoUrl) {
    showToast('សូមបញ្ចូល Link វីដេអូ!', 'warning');
    return;
  }

  showSubProgress(true, 'កំពុងចាប់ផ្តើម...', 5);

  try {
    const folder = elements.drawerFolderPath?.textContent || 'downloads';
    const res = await fetch('/api/subtitles/auto', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        video_url: videoUrl,
        folder: folder,
        base_name: baseName,
        target_lang: targetLang,
        embed_mp4: embed
      })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Failed to auto extract & translate');
    }

    state.lastGeneratedSubSrt = data.khmer_srt;
    state.lastGeneratedSubVtt = data.khmer_vtt;

    showSubProgress(true, 'បានបកប្រែ Subtitle ខ្មែរជោគជ័យ ១០០% ✓', 100);
    const actions = document.getElementById('subResultActions');
    if (actions) actions.style.display = 'flex';

    fetchSubPreview(data.khmer_vtt || data.khmer_srt);
    showToast('បានទាញយក និង បកប្រែជាភាសាខ្មែរជោគជ័យ!', 'success');
  } catch (err) {
    showSubProgress(true, `បរាជ័យ: ${err.message}`, 0);
    showToast(`Error: ${err.message}`, 'error');
  }
}

async function triggerTranslateSrtFile() {
  const pathInput = document.getElementById('subLocalSrtPathInput');
  const srtPath = pathInput ? pathInput.value.trim() : '';
  if (!srtPath) {
    showToast('សូមជ្រើសរើស ឬ បញ្ចូលផ្លូវឯកសារ .SRT!', 'warning');
    return;
  }

  showSubProgress(true, 'កំពុងបកប្រែឯកសារ .SRT ជាភាសាខ្មែរ...', 20);

  try {
    const res = await fetch('/api/subtitles/translate-file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ srt_path: srtPath, target_lang: 'km' })
    });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.detail || 'Translation failed');

    state.lastGeneratedSubSrt = data.khmer_srt;
    state.lastGeneratedSubVtt = data.khmer_vtt;

    showSubProgress(true, 'បានបកប្រែ Subtitle ខ្មែរជោគជ័យ ១០០% ✓', 100);
    const actions = document.getElementById('subResultActions');
    if (actions) actions.style.display = 'flex';
    fetchSubPreview(data.khmer_vtt || data.khmer_srt);
    showToast('ឯកសារ Subtitle ខ្មែរត្រូវបានបង្កើតជោគជ័យ!', 'success');
  } catch (err) {
    showSubProgress(true, `បរាជ័យ: ${err.message}`, 0);
    showToast(`Error: ${err.message}`, 'error');
  }
}

async function triggerEmbedMp4() {
  const mp4Input = document.getElementById('subEmbedMp4Path');
  const srtInput = document.getElementById('subEmbedSrtPath');
  const mp4Path = mp4Input ? mp4Input.value.trim() : '';
  const srtPath = srtInput ? srtInput.value.trim() : '';

  if (!mp4Path || !srtPath) {
    showToast('សូមបញ្ចូលផ្លូវឯកសារ MP4 និង SRT!', 'warning');
    return;
  }

  showSubProgress(true, 'កំពុងបញ្ចូល Subtitle ទៅក្នុងវីដេអូ MP4 (FFmpeg Soft-mux)...', 50);

  try {
    const res = await fetch('/api/subtitles/embed', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mp4_path: mp4Path, srt_path: srtPath })
    });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error('FFmpeg mux failed');

    showSubProgress(true, 'បានបញ្ចូល Subtitle ទៅក្នុង MP4 ជោគជ័យ ១០០% ✓', 100);
    showToast('បានបញ្ចូល Subtitle ទៅក្នុង MP4 ជោគជ័យ!', 'success');
  } catch (err) {
    showSubProgress(true, `បរាជ័យ: ${err.message}`, 0);
    showToast(`Error: ${err.message}`, 'error');
  }
}

function handleSubtitleFileSelect(event) {
  const file = event.target.files[0];
  if (!file) return;

  const dropzoneTitle = document.querySelector('.dropzone-title');
  if (dropzoneTitle) dropzoneTitle.textContent = `ឯកសារដែលបានជ្រើស: ${file.name}`;

  const reader = new FileReader();
  reader.onload = async (e) => {
    const text = e.target.result;
    showSubProgress(true, `កំពុងបកប្រែ ${file.name} ជាភាសាខ្មែរ...`, 25);
    try {
      const res = await fetch('/api/subtitles/translate-text', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ srt_text: text, target_lang: 'km' })
      });
      const data = await res.json();
      if (!res.ok || !data.success) throw new Error('Translation failed');

      state.lastGeneratedBlobSrt = new Blob([data.translated_srt], { type: 'text/plain;charset=utf-8' });
      state.lastGeneratedBlobVtt = new Blob([data.translated_vtt], { type: 'text/vtt;charset=utf-8' });

      showSubProgress(true, 'បានបកប្រែ Subtitle ខ្មែរជោគជ័យ ១០០% ✓', 100);
      const actions = document.getElementById('subResultActions');
      if (actions) actions.style.display = 'flex';
      const previewEl = document.getElementById('subLivePreviewText');
      if (previewEl) previewEl.textContent = data.translated_srt.slice(0, 1500) + '...';
      showToast('បានបកប្រែជាភាសាខ្មែរជោគជ័យ!', 'success');
    } catch (err) {
      showSubProgress(true, `បរាជ័យ: ${err.message}`, 0);
      showToast(`Error: ${err.message}`, 'error');
    }
  };
  reader.readAsText(file);
}

function showSubProgress(show, status, percent) {
  const box = document.getElementById('subProgressBox');
  const st = document.getElementById('subProgressStatus');
  const pct = document.getElementById('subProgressPercent');
  const bar = document.getElementById('subProgressBarFill');

  if (box) box.style.display = show ? 'flex' : 'none';
  if (st) st.textContent = status;
  if (pct) pct.textContent = `${Math.round(percent)}%`;
  if (bar) bar.style.width = `${percent}%`;
}

async function fetchSubPreview(path) {
  try {
    const res = await fetch(`/api/subtitles/track?path=${encodeURIComponent(path)}`);
    const txt = await res.text();
    const previewEl = document.getElementById('subLivePreviewText');
    if (previewEl) previewEl.textContent = txt.slice(0, 1500) + (txt.length > 1500 ? '\n\n... (មានទៀត)' : '');
  } catch (err) {
    console.error(err);
  }
}

function downloadGeneratedSub(format) {
  if (state.lastGeneratedBlobSrt && format === 'srt') {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(state.lastGeneratedBlobSrt);
    a.download = 'subtitle_khmer.km.srt';
    a.click();
    return;
  }
  if (state.lastGeneratedBlobVtt && format === 'vtt') {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(state.lastGeneratedBlobVtt);
    a.download = 'subtitle_khmer.km.vtt';
    a.click();
    return;
  }
  const path = format === 'vtt' ? state.lastGeneratedSubVtt : state.lastGeneratedSubSrt;
  if (path) {
    window.open(`/api/subtitles/download?path=${encodeURIComponent(path)}`, '_blank');
  } else {
    showToast('គ្មានឯកសារសម្រាប់ទាញយកទេ!', 'warning');
  }
}

// Global window bindings
window.openSubtitleStudioModal = openSubtitleStudioModal;
window.closeSubtitleStudioModal = closeSubtitleStudioModal;
window.switchSubStudioTab = switchSubStudioTab;
window.triggerAutoExtractSub = triggerAutoExtractSub;
window.triggerTranslateSrtFile = triggerTranslateSrtFile;
window.triggerEmbedMp4 = triggerEmbedMp4;
window.handleSubtitleFileSelect = handleSubtitleFileSelect;
window.downloadGeneratedSub = downloadGeneratedSub;
window.switchPlayerSubtitle = switchPlayerSubtitle;
window.autoExtractCurrentPlayerSub = autoExtractCurrentPlayerSub;
window.downloadCurrentSrt = downloadCurrentSrt;
window.closePlayerModal = closePlayerModal;
window.batchExtractDramaSubtitles = batchExtractDramaSubtitles;
window.openDubbingForActiveDrama = openDubbingForActiveDrama;
window.triggerDubbingFromStudio = triggerDubbingFromStudio;
window.triggerPlayerDubbing = triggerPlayerDubbing;

// ─── Download Manager Drawer & WebSocket ───────────────────────────────────

function toggleDownloadDrawer(show) {
  elements.downloadDrawer.style.display = show ? 'flex' : 'none';
}

function connectWebSocket() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const wsUrl = `${protocol}//${window.location.host}/ws/downloads`;

  state.socket = new WebSocket(wsUrl);

  state.socket.onmessage = (event) => {
    try {
      const msg = JSON.parse(event.data);
      if (msg.type === 'progress' && msg.data) {
        renderDownloadStatus(msg.data);
      } else if (msg.type === 'subtitle_progress' && msg.data) {
        const d = msg.data;
        showSubProgress(true, d.message || 'កំពុងបកប្រែជាភាសាខ្មែរ...', d.percent || 50);
      } else if (msg.type === 'subtitle_batch_progress' && msg.data) {
        const d = msg.data;
        showToast(`Subtitle ខ្មែរ: ភាគ ${d.current_ep}/${d.total_eps} (${d.percent ? Math.round(d.percent) + '%' : ''})`, 'info');
      } else if (msg.type === 'subtitle_batch_completed' && msg.data) {
        showToast(`បានទាញយក និង បកប្រែ Subtitle ខ្មែរគ្រប់ភាគជោគជ័យ!`, 'success');
      } else if (msg.type === 'dubbing_progress' && msg.data) {
        const d = msg.data;
        showSubProgress(true, d.message || 'កំពុងដំណើរការ Dubbing សំឡេងខ្មែរ...', d.percent || 50);
        if (d.percent === 100) {
          showToast('បានបង្កើតវីដេអូនិយាយខ្មែរជោគជ័យ!', 'success');
        }
      }
    } catch (err) {
      console.error('WS Parse Error:', err);
    }
  };

  state.socket.onclose = () => {
    // Reconnect after 3 seconds
    setTimeout(connectWebSocket, 3000);
  };

  // Heartbeat ping every 25 seconds
  setInterval(() => {
    if (state.socket && state.socket.readyState === WebSocket.OPEN) {
      state.socket.send('ping');
    }
  }, 25000);
}

function renderDownloadStatus(data) {
  state.downloadStatus = data;
  state.isPaused = data.is_paused;

  // Update Top Nav Badge
  const activeCount = data.active || 0;
  if (activeCount > 0) {
    elements.activeCountBadge.style.display = 'inline-flex';
    elements.activeCountBadge.textContent = activeCount;
  } else {
    elements.activeCountBadge.style.display = 'none';
  }

  // Update Drawer Summary
  const speedMb = (data.total_speed / (1024 * 1024)).toFixed(1);
  elements.drawerOverallSpeed.textContent = `${speedMb} MB/s | ${data.active} Active`;
  elements.drawerOverallPercent.textContent = `${data.overall_progress}%`;
  elements.drawerOverallProgressBar.style.width = `${data.overall_progress}%`;

  elements.drawerCountTotal.textContent = `សរុប: ${data.total_tasks}`;
  elements.drawerCountCompleted.textContent = `ជោគជ័យ: ${data.completed}`;
  elements.drawerCountActive.textContent = `កំពុងទាញ: ${data.active}`;
  elements.drawerCountQueued.textContent = `ក្នុងជួរ: ${data.queued}`;

  const drawerFailedEl = document.getElementById('drawerCountFailed');
  const btnRetryFailed = document.getElementById('btnRetryFailed');
  const retryFailedCount = document.getElementById('retryFailedCount');
  const failedCount = data.errors || 0;
  if (drawerFailedEl) {
    drawerFailedEl.style.display = failedCount > 0 ? 'inline' : 'none';
    drawerFailedEl.textContent = `បរាជ័យ: ${failedCount}`;
  }
  if (btnRetryFailed) {
    btnRetryFailed.style.display = failedCount > 0 ? 'inline-flex' : 'none';
    if (retryFailedCount) retryFailedCount.textContent = failedCount;
  }

  // Update Pause/Resume Button
  elements.pauseLabel.textContent = data.is_paused ? 'បន្ត' : 'ផ្អាក';
  elements.pauseIcon.textContent = data.is_paused ? 'play_arrow' : 'pause';

  // Render Tasks
  const tasks = data.tasks || [];
  if (tasks.length === 0) {
    elements.drawerTaskList.innerHTML = `
      <div class="empty-state" id="drawerEmptyState">
        <span class="material-symbols-outlined empty-icon">inbox</span>
        <p>មិនទាន់មានការទាញយកនៅឡើយទេ</p>
        <span class="empty-sub">ចុច "ទាញយកគ្រប់ភាគទាំងអស់" លើរឿងណាមួយដើម្បីចាប់ផ្តើម</span>
      </div>`;
    return;
  }

  elements.drawerTaskList.innerHTML = '';
  tasks.forEach(task => {
    const card = document.createElement('div');
    card.className = 'task-card';

    const statusMap = {
      queued: { label: 'ក្នុងជួរ', class: 'status-queued' },
      resolving: { label: 'ដោះសោ VIP...', class: 'status-resolving' },
      downloading: { label: `ទាញយក ${task.progress}%`, class: 'status-downloading' },
      decrypting: { label: 'Decrypt AES...', class: 'status-decrypting' },
      completed: { label: 'ជោគជ័យ', class: 'status-completed' },
      error: { label: 'បរាជ័យ', class: 'status-error' },
      cancelled: { label: 'បានបោះបង់', class: 'status-cancelled' },
    };

    const statusInfo = statusMap[task.status] || { label: task.status, class: 'status-queued' };
    const speedStr = task.speed > 0 ? `${(task.speed / (1024 * 1024)).toFixed(1)} MB/s` : '';
    const downloadedMb = (task.downloaded_bytes / (1024 * 1024)).toFixed(1);
    const totalMb = task.total_bytes > 0 ? (task.total_bytes / (1024 * 1024)).toFixed(1) : '?';

    card.innerHTML = `
      <div class="task-top">
        <div class="task-title-group">
          <div class="task-series-title">${escapeHtml(task.series_title)}</div>
          <div class="task-ep-title">${escapeHtml(task.episode_title)} ${task.is_vip ? '<span class="meta-pill vip" style="font-size:10px;padding:1px 6px;">VIP</span>' : ''}</div>
        </div>
        <span class="task-status-badge ${statusInfo.class}">${statusInfo.label}</span>
      </div>

      <div class="task-progress-track">
        <div class="task-progress-fill" style="width: ${task.progress}%;"></div>
      </div>

      ${task.status === 'error' && task.error_msg ? `
        <div style="font-size: 11px; color: #ff5252; margin: 4px 0 2px 0; display: flex; align-items: center; gap: 4px;">
          <span class="material-symbols-outlined" style="font-size: 13px;">error_outline</span>
          <span>${escapeHtml(task.error_msg)}</span>
        </div>
      ` : ''}

      <div class="task-bottom">
        <span>${downloadedMb} MB / ${totalMb} MB</span>
        <span class="task-speed">${speedStr}</span>
        ${task.status === 'downloading' || task.status === 'queued' ? `
          <button class="task-cancel-btn" title="បោះបង់" onclick="cancelTask('${task.task_id}')">
            <span class="material-symbols-outlined">close</span>
          </button>
        ` : ''}
        ${task.status === 'completed' ? `
          <a href="/api/download/file/${encodeURIComponent(task.task_id)}" download style="background: rgba(6, 182, 212, 0.16); border: 1px solid rgba(6, 182, 212, 0.45); color: #38bdf8; border-radius: 6px; padding: 2px 8px; font-size: 11px; text-decoration: none; display: inline-flex; align-items: center; gap: 4px; font-weight: 600;">
            <span class="material-symbols-outlined" style="font-size: 13px;">download</span>
            <span>Save MP4</span>
          </a>
        ` : ''}
        ${task.status === 'error' || task.status === 'cancelled' ? `
          <button class="task-retry-btn" title="ព្យាយាមទាញយកឡើងវិញ" onclick="retryTask('${task.task_id}')" style="background: rgba(0, 234, 116, 0.15); border: 1px solid rgba(0, 234, 116, 0.4); color: #00ea74; border-radius: 6px; padding: 2px 8px; font-size: 11px; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;">
            <span class="material-symbols-outlined" style="font-size: 13px;">refresh</span>
            <span>Retry</span>
          </button>
        ` : ''}
      </div>
    `;

    elements.drawerTaskList.appendChild(card);
  });
}

async function togglePauseDownloads() {
  const endpoint = state.isPaused ? '/api/download/resume' : '/api/download/pause';
  await fetch(endpoint, { method: 'POST' });
}

async function cancelTask(taskId) {
  await fetch('/api/download/cancel', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task_id: taskId })
  });
}

async function cancelAllDownloads() {
  if (confirm('តើអ្នកពិតជាចង់បញ្ឈប់ការទាញយកទាំងអស់មែនទេ?')) {
    await fetch('/api/download/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({})
    });
    showToast('បានបញ្ឈប់ការទាញយកទាំងអស់', 'info');
  }
}

async function clearCompletedDownloads() {
  await fetch('/api/download/clear', { method: 'POST' });
  showToast('បានសម្អាតបញ្ជីដែលបានបញ្ចប់', 'info');
}

async function openDownloadFolder() {
  try {
    const res = await fetch('/api/system/open-folder', { method: 'POST' });
    const data = await res.json();
    if (data.status === 'success') {
      showToast(`បានបើកថត: ${data.folder}`, 'success');
    } else {
      showToast(`កំហុស: ${data.message}`, 'error');
    }
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  }
}

// ─── Folder Settings & Windows Dialog ──────────────────────────────────────

async function loadSystemConfig() {
  try {
    const res = await fetch('/api/system/config');
    const cfg = await res.json();
    if (cfg && cfg.download_dir) {
      syncFolderDisplay(cfg.download_dir);
    }
    if (cfg && cfg.dramabox_token) {
      if (elements.dramaboxTokenInput) elements.dramaboxTokenInput.value = cfg.dramabox_token;
      if (elements.dramaboxTokenStatus) {
        elements.dramaboxTokenStatus.textContent = 'VIP Token សកម្ម (ដោះសោរគ្រប់ភាគ 100%)';
        elements.dramaboxTokenStatus.style.background = 'rgba(16, 185, 129, 0.15)';
        elements.dramaboxTokenStatus.style.color = '#34d399';
      }
    } else {
      if (elements.dramaboxTokenStatus) {
        elements.dramaboxTokenStatus.textContent = 'Free Guest (បាន 20 ភាគ 1080p)';
        elements.dramaboxTokenStatus.style.background = 'rgba(255, 255, 255, 0.07)';
        elements.dramaboxTokenStatus.style.color = '#94a3b8';
      }
    }
  } catch (err) {
    console.warn('Could not load system config:', err);
  }
}

async function saveDramaboxTokenSettings() {
  if (!elements.dramaboxTokenInput) return;
  const token = elements.dramaboxTokenInput.value.trim();
  try {
    const res = await fetch('/api/system/dramabox-token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: token })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Failed to save token');

    if (token) {
      if (elements.dramaboxTokenStatus) {
        elements.dramaboxTokenStatus.textContent = 'VIP Token សកម្ម (ដោះសោរគ្រប់ភាគ 100%)';
        elements.dramaboxTokenStatus.style.background = 'rgba(16, 185, 129, 0.15)';
        elements.dramaboxTokenStatus.style.color = '#34d399';
      }
      showToast('រក្សាទុក DramaBox VIP Token ជោគជ័យ!', 'success');
    } else {
      if (elements.dramaboxTokenStatus) {
        elements.dramaboxTokenStatus.textContent = 'Free Guest (បាន 20 ភាគ 1080p)';
        elements.dramaboxTokenStatus.style.background = 'rgba(255, 255, 255, 0.07)';
        elements.dramaboxTokenStatus.style.color = '#94a3b8';
      }
      showToast('បានសម្អាត Token - ប្តូរមកប្រើ Free Guest', 'info');
    }
  } catch (err) {
    showToast(`កំហុសរក្សាទុក Token: ${err.message}`, 'error');
  }
}

function syncFolderDisplay(folderPath) {
  if (!folderPath) return;
  state.downloadDir = folderPath;

  // Shorten path for navbar button (e.g., folder name or drive)
  const parts = folderPath.replace(/\\/g, '/').split('/').filter(Boolean);
  const shortName = parts.length > 0 ? parts[parts.length - 1] : 'Downloads';

  if (elements.navFolderLabel) {
    elements.navFolderLabel.textContent = shortName;
  }
  if (elements.modalFolderDisplay) {
    elements.modalFolderDisplay.textContent = folderPath;
  }
  if (elements.drawerFolderPath) {
    elements.drawerFolderPath.textContent = folderPath;
  }
  if (elements.folderInput) {
    elements.folderInput.value = folderPath;
  }
}

function openFolderModal() {
  if (elements.folderModal) {
    elements.folderModal.style.display = 'flex';
    if (state.downloadDir && elements.folderInput) {
      elements.folderInput.value = state.downloadDir;
    }
    if (elements.folderInput) {
      elements.folderInput.focus();
    }
  }
}

function closeFolderModal() {
  if (elements.folderModal) {
    elements.folderModal.style.display = 'none';
  }
}

async function browseWindowsFolder() {
  if (!elements.btnBrowseWindowsFolder) return;
  const originalHtml = elements.btnBrowseWindowsFolder.innerHTML;
  elements.btnBrowseWindowsFolder.disabled = true;
  elements.btnBrowseWindowsFolder.innerHTML = `<span class="material-symbols-outlined spin">progress_activity</span> <span>កំពុងបើកផ្ទាំង Windows Dialog...</span>`;

  try {
    showToast('ផ្ទាំងជ្រើសរើស Folder កំពុងបើកលើអេក្រង់ Windows របស់អ្នក...', 'info');
    const res = await fetch('/api/system/browse-folder', { method: 'POST' });
    const data = await res.json();

    if (data.status === 'success' && data.folder) {
      syncFolderDisplay(data.folder);
      showToast(`បានប្តូរ Folder ទៅ៖ ${data.folder}`, 'success');
      closeFolderModal();
    } else {
      showToast('បានបោះបង់ការរើស Folder', 'info');
    }
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  } finally {
    elements.btnBrowseWindowsFolder.disabled = false;
    elements.btnBrowseWindowsFolder.innerHTML = originalHtml;
  }
}

async function applyFolderSettings() {
  if (!elements.folderInput) return;
  const path = elements.folderInput.value.trim();
  if (!path) {
    showToast('សូមបញ្ចូលផ្លូវថត (Path) ត្រឹមត្រូវ', 'error');
    return;
  }

  try {
    const res = await fetch('/api/system/set-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ folder: path })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Failed to update folder');

    syncFolderDisplay(data.folder);
    showToast(`រក្សាទុក Folder ថ្មីជោគជ័យ: ${data.folder}`, 'success');
    closeFolderModal();
  } catch (err) {
    showToast(`កំហុស: ${err.message}`, 'error');
  }
}

// ─── Toast Notifications ───────────────────────────────────────────────────

function showToast(message, type = 'info') {
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;

  const iconMap = {
    success: 'check_circle',
    error: 'warning',
    info: 'info'
  };

  toast.innerHTML = `
    <span class="material-symbols-outlined">${iconMap[type] || 'info'}</span>
    <span>${escapeHtml(message)}</span>
  `;

  elements.toastContainer.appendChild(toast);

  setTimeout(() => {
    toast.style.animation = 'toastIn 0.3s reverse forwards';
    setTimeout(() => toast.remove(), 300);
  }, 3500);
}

// ─── Utilities ─────────────────────────────────────────────────────────────

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

// ─── Retry & Failed Tasks Handlers ──────────────────────────────────────────

async function retryTask(taskId) {
  try {
    const res = await fetch(`/api/download/retry/${encodeURIComponent(taskId)}`, { method: 'POST' });
    if (res.ok) {
      showToast('កំពុងចាប់ផ្តើមទាញយកភាគនេះឡើងវិញ...', 'info');
    } else {
      const err = await res.json();
      showToast(`បរាជ័យ: ${err.detail || 'Could not retry'}`, 'error');
    }
  } catch (e) {
    showToast(`Error: ${e.message}`, 'error');
  }
}

async function retryAllFailedDownloads() {
  try {
    showToast('កំពុងបញ្ជូនភាគបរាជ័យដើម្បីទាញយកឡើងវិញ...', 'info');
    const res = await fetch('/api/download/retry-failed', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({})
    });
    const data = await res.json();
    if (res.ok) {
      showToast(`បានបញ្ចូល ${data.retried_count} ភាគដើម្បីទាញយកឡើងវិញ!`, 'success');
    } else {
      showToast(`Error: ${data.detail || 'Failed to retry'}`, 'error');
    }
  } catch (e) {
    showToast(`Error: ${e.message}`, 'error');
  }
}

// ─── iQIYI VIP Cookies Management ──────────────────────────────────────────

async function openCookiesModal() {
  const modal = document.getElementById('cookiesModal');
  if (modal) {
    modal.style.display = 'flex';
    checkCookieStatus();
  }
}

function closeCookiesModal() {
  const modal = document.getElementById('cookiesModal');
  if (modal) modal.style.display = 'none';
}

async function checkCookieStatus() {
  try {
    const res = await fetch('/api/iqiyi/cookie-status');
    if (!res.ok) return;
    const data = await res.json();
    const titleEl = document.getElementById('cookieStatusTitle');
    const descEl = document.getElementById('cookieStatusDesc');
    const iconEl = document.getElementById('cookieStatusIcon');
    const bannerEl = document.getElementById('cookieStatusBanner');
    const dotEl = document.getElementById('cookiesStatusDot');

    if (data.has_cookies) {
      if (dotEl) dotEl.style.display = 'inline-block';
      if (titleEl) titleEl.textContent = data.has_vip_auth ? 'ស្ថានភាព: បានភ្ជាប់ VIP Cookies រួចរាល់ ✓' : 'ស្ថានភាព: មាន Cookies (បានផ្ទុក)';
      if (descEl) descEl.textContent = `ចំនួន: ${data.count} cookies (${data.file_exists ? 'រក្សាទុកក្នុង iqiyi_cookies.txt' : 'Active'})`;
      if (iconEl) {
        iconEl.textContent = 'verified';
        iconEl.style.color = '#00ea74';
      }
      if (bannerEl) {
        bannerEl.style.background = 'rgba(0, 234, 116, 0.12)';
        bannerEl.style.borderColor = 'rgba(0, 234, 116, 0.4)';
      }
    } else {
      if (dotEl) dotEl.style.display = 'none';
      if (titleEl) titleEl.textContent = 'ស្ថានភាព: មិនទាន់មាន Cookies នៅឡើយទេ ⚠️';
      if (descEl) descEl.textContent = 'សូមបិទភ្ជាប់ Cookie String ខាងក្រោម ឬបើក run.bat ជា Administrator';
      if (iconEl) {
        iconEl.textContent = 'warning';
        iconEl.style.color = '#ffaa00';
      }
      if (bannerEl) {
        bannerEl.style.background = 'rgba(255, 170, 0, 0.1)';
        bannerEl.style.borderColor = 'rgba(255, 170, 0, 0.3)';
      }
    }
  } catch (e) {
    console.error('Cookie status check failed:', e);
  }
}

async function savePastedCookies() {
  const input = document.getElementById('cookieTextInput');
  const val = input ? input.value.trim() : '';
  if (!val) {
    showToast('សូមបិទភ្ជាប់ Cookie String ឬ Netscape cookies.txt ជាមុនសិន', 'info');
    return;
  }
  try {
    showToast('កំពុងវិភាគ និងរក្សាទុក Cookies...', 'info');
    const res = await fetch('/api/iqiyi/save-cookies', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cookie_string: val })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Failed to save');
    showToast(`ជោគជ័យ! បានរក្សាទុក ${data.cookies_loaded} cookies រួចរាល់`, 'success');
    input.value = '';
    checkCookieStatus();
  } catch (e) {
    showToast(`កំហុស: ${e.message}`, 'error');
  }
}

async function refreshCookiesFromBrowser() {
  try {
    showToast('កំពុងអាន Cookies ពី Browser (Chrome / Edge / Firefox)...', 'info');
    const res = await fetch('/api/iqiyi/refresh-cookies', { method: 'POST' });
    const data = await res.json();
    if (data.status === 'success') {
      showToast(`ជោគជ័យ! បានអាន cookies ពី ${data.browser}`, 'success');
    } else {
      showToast(data.message, 'info');
    }
    checkCookieStatus();
  } catch (e) {
    showToast(`Error: ${e.message}`, 'error');
  }
}

// ─── Multi-Theme System (4 Dynamic Cinema Styles) ──────────────────────────

const THEMES = {
  classic: {
    name: 'Taikry Classic Gold',
    labelKm: 'Classic Gold',
    color: '#00d2ff',
    desc: 'Midnight Navy & Royal Gold'
  },
  cyberpunk: {
    name: 'Cyberpunk Neon HUD',
    labelKm: 'Cyber Neon',
    color: '#00f2fe',
    desc: 'Electric Cyan & Neon Laser'
  },
  netflix: {
    name: 'Netflix Studio Velvet',
    labelKm: 'Netflix Studio',
    color: '#e50914',
    desc: 'Cinema Velvet Red & Pure Obsidian'
  },
  aurora: {
    name: 'Midnight Aurora Glass',
    labelKm: 'Aurora Glass',
    color: '#00f5a0',
    desc: 'Emerald Mint & Cosmic Violet'
  }
};

function initThemeSystem() {
  const savedTheme = localStorage.getItem('taikry_theme') || 'classic';
  applyTheme(savedTheme, false);

  // Close modal when clicking backdrop
  const modal = document.getElementById('themeModal');
  if (modal) {
    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeThemeModal();
    });
  }

  // Keyboard shortcut: Press 'T' (outside input) to toggle theme modal
  window.addEventListener('keydown', (e) => {
    if (e.key === 't' || e.key === 'T') {
      const activeTag = document.activeElement ? document.activeElement.tagName.toLowerCase() : '';
      if (activeTag !== 'input' && activeTag !== 'textarea') {
        const m = document.getElementById('themeModal');
        if (m) {
          if (m.style.display === 'flex') closeThemeModal();
          else openThemeModal();
        }
      }
    }
  });
}

function openThemeModal() {
  const modal = document.getElementById('themeModal');
  if (modal) modal.style.display = 'flex';
}

function closeThemeModal() {
  const modal = document.getElementById('themeModal');
  if (modal) modal.style.display = 'none';
}

function selectTheme(themeName) {
  if (!THEMES[themeName]) return;
  applyTheme(themeName, true);
  closeThemeModal();
}

function applyTheme(themeName, showNotification = false) {
  const theme = THEMES[themeName] || THEMES.classic;
  document.body.setAttribute('data-theme', themeName);
  localStorage.setItem('taikry_theme', themeName);

  // Update button label and indicator
  const labelEl = document.getElementById('currentThemeLabel');
  const dotEl = document.getElementById('themeColorDot');
  if (labelEl) labelEl.textContent = theme.labelKm;
  if (dotEl) {
    dotEl.style.background = theme.color;
    dotEl.style.boxShadow = `0 0 8px ${theme.color}`;
  }

  // Update active state in theme modal grid
  const cards = document.querySelectorAll('.theme-card');
  cards.forEach(card => {
    if (card.getAttribute('data-theme') === themeName) {
      card.classList.add('active');
    } else {
      card.classList.remove('active');
    }
  });

  if (showNotification) {
    showToast(`បានប្តូរស្ទីលទៅ៖ ${theme.name} ✨`, 'success');
  }
}

// ─── Auto-Check Update System (Telegram Powered) ───────────────────────────
let cachedUpdateInfo = null;

async function checkAppUpdate(manual = false) {
  const icon = document.getElementById('updateNavIcon');
  if (icon && manual) icon.classList.add('rotating');

  try {
    const res = await fetch('/api/system/check-update');
    const data = await res.json();
    cachedUpdateInfo = data;

    if (data && data.current_version) {
      const badge = document.getElementById('navVersionBadge');
      if (badge) badge.textContent = `v${data.current_version}`;
    }

    if (data && data.has_update) {
      const alertDot = document.getElementById('updateAlertDot');
      if (alertDot) alertDot.style.display = 'block';

      // Open update modal automatically if update is found
      openUpdateModal(data);
    } else {
      const alertDot = document.getElementById('updateAlertDot');
      if (alertDot) alertDot.style.display = 'none';

      if (manual) {
        showToast(`🎉 អ្នកកំពុងប្រើប្រាស់ Version ចុងក្រោយបំផុតហើយ (v${data.current_version || '31.0'})`, 'success');
      }
    }
  } catch (err) {
    console.warn('[Update] Failed to check for updates:', err);
    if (manual) {
      showToast('មិនអាចពិនិត្យមើល Version ថ្មីបានទេ (សូមពិនិត្យ Internet)', 'error');
    }
  } finally {
    if (icon && manual) {
      setTimeout(() => icon.classList.remove('rotating'), 600);
    }
  }
}

function openUpdateModal(data = null) {
  const info = data || cachedUpdateInfo;
  const modal = document.getElementById('updateModal');
  if (!modal) return;

  if (info) {
    const curEl = document.getElementById('updateCurrentVer');
    const latEl = document.getElementById('updateLatestVer');
    const logEl = document.getElementById('updateChangelogText');
    const btnDl = document.getElementById('btnDownloadUpdate');
    const chEl = document.getElementById('updateChannelLabel');

    if (curEl) curEl.textContent = `v${info.current_version || '31.0.0'}`;
    if (latEl) latEl.textContent = `v${info.latest_version || '32.0.0'}`;
    if (logEl) logEl.textContent = info.changelog || 'កំណែអាប់ដេតថ្មី ជួសជុលបញ្ហា និងបង្កើនល្បឿនដំណើរការ។';
    if (btnDl && info.download_url) btnDl.href = info.download_url;
    if (chEl && info.channel) chEl.textContent = `@${info.channel}`;
  }

  modal.style.display = 'flex';
}

function closeUpdateModal() {
  const modal = document.getElementById('updateModal');
  if (modal) modal.style.display = 'none';
}

function toggleEditChannel() {
  const row = document.getElementById('editChannelRow');
  if (row) {
    row.style.display = row.style.display === 'none' ? 'block' : 'none';
  }
}

async function saveCustomChannel() {
  const input = document.getElementById('customChannelInput');
  if (!input) return;
  const channel = input.value.trim().replace(/^@/, '');
  if (!channel) {
    showToast('សូមបញ្ចូលឈ្មោះ Channel!', 'error');
    return;
  }

  try {
    const res = await fetch('/api/system/update-channel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ channel })
    });
    const data = await res.json();
    if (data && data.status === 'success') {
      showToast(`បានរក្សាទុក Telegram Channel: @${data.channel}`, 'success');
      const chEl = document.getElementById('updateChannelLabel');
      if (chEl) chEl.textContent = `@${data.channel}`;
      toggleEditChannel();
      checkAppUpdate(true);
    }
  } catch (err) {
    showToast('បរាជ័យក្នុងការរក្សាទុក Channel', 'error');
  }
}

// ─── VIP License & Activation System ───────────────────────────────────────
let cachedLicenseStatus = null;

async function checkLicenseStatus() {
  try {
    const res = await fetch('/api/license/status');
    const data = await res.json();
    cachedLicenseStatus = data;
    renderLicenseStatus(data);
  } catch (err) {
    console.warn('[License] Failed to fetch license status:', err);
  }
}

function renderLicenseStatus(data) {
  if (!data) return;

  const navLabel = document.getElementById('navLicenseLabel');
  if (navLabel) {
    if (data.licensed) {
      navLabel.textContent = data.is_trial ? 'Trial' : 'VIP Active';
      navLabel.style.color = data.is_trial ? '#38bdf8' : '#f59e0b';
    } else {
      navLabel.textContent = 'Free/Locked';
      navLabel.style.color = '#ef4444';
    }
  }

  const hwidInput = document.getElementById('machineHwidInput');
  if (hwidInput && data.hwid) {
    hwidInput.value = data.hwid;
  }

  const tierBadge = document.getElementById('licenseTierBadge');
  if (tierBadge) {
    tierBadge.textContent = data.tier || 'FREE';
    if (!data.licensed) {
      tierBadge.style.background = '#ef4444';
    } else if (data.is_trial) {
      tierBadge.style.background = '#0284c7';
    } else {
      tierBadge.style.background = 'linear-gradient(135deg, #f59e0b 0%, #d97706 100%)';
    }
  }

  const daysRem = document.getElementById('licenseDaysRemaining');
  if (daysRem) {
    if (typeof data.days_remaining === 'number') {
      daysRem.textContent = `នៅសល់ ${data.days_remaining} ថ្ងៃ`;
    } else {
      daysRem.textContent = data.days_remaining || data.status_text || '';
    }
  }

  const expDetail = document.getElementById('licenseExpiresAt');
  if (expDetail && data.expires_at) {
    expDetail.textContent = data.expires_at;
  }
}

function openLicenseModal(defaultTab = 'aba') {
  const modal = document.getElementById('licenseModal');
  if (modal) {
    modal.style.display = 'flex';
    modal.classList.add('active');
    try { checkLicenseStatus(); } catch(e) {}
    try { switchLicenseTab(defaultTab); } catch(e) {}
    try { loadPaywayConfig(); } catch(e) {}
  }
}

function closeLicenseModal() {
  const modal = document.getElementById('licenseModal');
  if (modal) {
    modal.style.display = 'none';
    modal.classList.remove('active');
  }
  clearInterval(paywayPollInterval);
  if (paywayEventSource) { paywayEventSource.close(); paywayEventSource = null; }
  clearInterval(paywayCountdownInterval);
  if (window.location.hash === '#license' || window.location.hash === '#aba') {
    history.replaceState(null, '', window.location.pathname);
  }
}

// ─── ABA PayWay & KHQR State Management ─────────────────────────────────────
let currentPayWayTranId = null;
let paywayPollInterval = null;
let paywayEventSource = null;
let paywayCountdownInterval = null;
let paywayRemainingSeconds = 900; // 15 mins
let currentAbaPlanDays = 30;

function switchLicenseTab(tab) {
  const tabs = ['aba', 'manual', 'config'];
  tabs.forEach(t => {
    const btnName = `btnLicTab${t.charAt(0).toUpperCase() + t.slice(1)}`;
    const viewName = `licTab${t.charAt(0).toUpperCase() + t.slice(1)}View`;
    const btn = document.getElementById(btnName);
    const view = document.getElementById(viewName);
    if (btn) btn.classList.toggle('active', t === tab);
    if (view) {
      view.classList.toggle('active', t === tab);
      view.style.display = t === tab ? 'block' : 'none';
    }
  });

  if (tab === 'config') {
    loadPaywayConfig();
  }
}

function onAbaPlanSelected(days) {
  currentAbaPlanDays = parseInt(days, 10);
  const price30 = document.getElementById('displayPrice30')?.textContent || '5.00';
  const price365 = document.getElementById('displayPrice365')?.textContent || '30.00';
  const price0 = document.getElementById('displayPrice0')?.textContent || '50.00';

  let currentPrice = price30;
  if (currentAbaPlanDays === 365) currentPrice = price365;
  else if (currentAbaPlanDays === 0) currentPrice = price0;

  const btnLabel = document.getElementById('btnCreateAbaLabel');
  if (btnLabel) {
    btnLabel.textContent = `បង្កើត ABA KHQR ស្កេនទូទាត់ ($${currentPrice})`;
  }
}

async function createAbaPayment() {
  const btn = document.getElementById('btnCreateAbaPayment');
  if (btn) btn.disabled = true;

  try {
    const hwid = cachedLicenseStatus?.hwid || '';
    const res = await fetch('/api/payway/create', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        hwid: hwid,
        plan_days: currentAbaPlanDays
      })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.detail || data.message || 'Failed to create payment');
    }

    currentPayWayTranId = data.tran_id;

    // Render QR Code and metadata
    const qrImg = document.getElementById('abaQrImage');
    if (qrImg) qrImg.src = data.qr_image_url;

    const amtDisp = document.getElementById('abaQrAmountDisplay');
    if (amtDisp) {
      amtDisp.textContent = data.currency === 'KHR'
        ? `${Number(data.amount).toLocaleString()} KHR`
        : `$${data.amount} ${data.currency || 'USD'}`;
    }

    const curBadge = document.getElementById('abaQrCurrencyBadge');
    if (curBadge) curBadge.textContent = data.currency || 'USD';

    const gwTitle = document.getElementById('abaGatewayTitle');
    const gwSub = document.getElementById('abaGatewaySub');
    if (gwTitle) gwTitle.textContent = data.provider === 'aba_payway' ? 'ABA PAYWAY' : 'BAKONG KHQR';
    if (gwSub) gwSub.textContent = data.provider === 'aba_payway' ? 'ABA Instant Payment' : 'Bakong Open API Real-Time';

    const planTitle = document.getElementById('abaQrPlanTitle');
    if (planTitle) planTitle.textContent = data.plan_name;

    const expPreview = document.getElementById('abaQrExpiryPreview');
    if (expPreview) expPreview.textContent = `ផុតកំណត់៖ ${data.expiry_preview}`;

    const tranDisp = document.getElementById('abaTranIdDisplay');
    if (tranDisp) tranDisp.textContent = data.tran_id;

    const sandBadge = document.getElementById('abaSandboxBadge');
    if (sandBadge) sandBadge.style.display = data.is_sandbox ? 'inline-block' : 'none';

    // Switch view to QR Display Box
    const planPicker = document.getElementById('abaPlanPickerSection');
    const qrDisplay = document.getElementById('abaQrDisplaySection');
    const successSec = document.getElementById('abaSuccessSection');
    if (planPicker) planPicker.style.display = 'none';
    if (qrDisplay) qrDisplay.style.display = 'block';
    if (successSec) successSec.style.display = 'none';

    // Start Timer & Polling
    startPaywayTimer(data.timeout_seconds || 900);
    startPaywayPolling(data.tran_id);
    showToast('បានបង្កើត ABA KHQR រួចរាល់! សូមស្កេនតាម ABA Mobile App', 'info');
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

function startPaywayTimer(seconds) {
  clearInterval(paywayCountdownInterval);
  paywayRemainingSeconds = seconds;
  updateTimerDisplay();

  paywayCountdownInterval = setInterval(() => {
    paywayRemainingSeconds--;
    if (paywayRemainingSeconds <= 0) {
      clearInterval(paywayCountdownInterval);
      clearInterval(paywayPollInterval);
      const pollStatus = document.getElementById('abaPollStatusText');
      if (pollStatus) pollStatus.textContent = 'ការទូទាត់ផុតកំណត់ពេល (Expired)';
      showToast('ការទូទាត់បានផុតកំណត់ពេល សូមបង្កើត QR ឡើងវិញ', 'warning');
    } else {
      updateTimerDisplay();
    }
  }, 1000);
}

function updateTimerDisplay() {
  const timerDisp = document.getElementById('abaCountdownTimer');
  if (!timerDisp) return;
  const m = Math.floor(paywayRemainingSeconds / 60);
  const s = paywayRemainingSeconds % 60;
  timerDisp.textContent = `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function startPaywayPolling(tranId) {
  clearInterval(paywayPollInterval);
  if (paywayEventSource) {
    paywayEventSource.close();
    paywayEventSource = null;
  }

  const handlePayUpdate = (data) => {
    if (!data) return;
    if (data.paid) {
      clearInterval(paywayPollInterval);
      if (paywayEventSource) { paywayEventSource.close(); paywayEventSource = null; }
      clearInterval(paywayCountdownInterval);
      showAbaPaymentSuccess(data);
    } else if (data.message) {
      const pollStatus = document.getElementById('abaPollStatusText');
      if (pollStatus) pollStatus.textContent = data.message;
    }
  };

  if (window.EventSource) {
    paywayEventSource = new EventSource(`/api/payway/stream/${encodeURIComponent(tranId)}`);
    paywayEventSource.addEventListener('status', (ev) => {
      try {
        handlePayUpdate(JSON.parse(ev.data));
      } catch (e) {}
    });
    paywayEventSource.onerror = () => {
      if (paywayEventSource) {
        paywayEventSource.close();
        paywayEventSource = null;
      }
      if (!paywayPollInterval) {
        paywayPollInterval = setInterval(async () => {
          try {
            const res = await fetch(`/api/payway/check-status?tran_id=${encodeURIComponent(tranId)}`);
            handlePayUpdate(await res.json());
          } catch (err) {
            console.warn('[PayWay] Polling error:', err);
          }
        }, 2500);
      }
    };
  } else {
    paywayPollInterval = setInterval(async () => {
      try {
        const res = await fetch(`/api/payway/check-status?tran_id=${encodeURIComponent(tranId)}`);
        handlePayUpdate(await res.json());
      } catch (err) {
        console.warn('[PayWay] Polling error:', err);
      }
    }, 2500);
  }
}

function showAbaPaymentSuccess(data) {
  const qrDisplay = document.getElementById('abaQrDisplaySection');
  const successSec = document.getElementById('abaSuccessSection');
  if (qrDisplay) qrDisplay.style.display = 'none';
  if (successSec) successSec.style.display = 'block';

  // Populate License Key & Expiration Date
  const keyInput = document.getElementById('abaSuccessKeyInput');
  if (keyInput) keyInput.value = data.key || 'TK-VIP-XXXX';

  const expText = document.getElementById('abaSuccessExpiryText');
  if (expText) expText.textContent = data.expires_at || 'អចិន្ត្រៃយ៍ (Lifetime)';

  const planText = document.getElementById('abaSuccessPlanName');
  if (planText) planText.textContent = data.plan_name || 'VIP';

  showToast('🎉 ការទូទាត់ជោគជ័យ! ប្រព័ន្ធបានបង្កើត License Key និងដោះសោ VIP ជូនរួចរាល់!', 'success');

  // Ensure per-device browser cookie is activated on remote phones/PCs
  if (data.key) {
    fetch('/api/license/activate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key: data.key, hwid: data.hwid || cachedLicenseStatus?.hwid || '' })
    }).then(() => checkLicenseStatus()).catch(() => checkLicenseStatus());
  } else {
    checkLicenseStatus();
  }
}

async function simulateCurrentAbaPayment() {
  if (!currentPayWayTranId) {
    showToast('មិនមានប្រតិបត្តិការដែលកំពុងដំណើរការទេ', 'error');
    return;
  }

  const btn = document.getElementById('btnSimulateAbaPay');
  if (btn) btn.disabled = true;

  try {
    const res = await fetch('/api/payway/simulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tran_id: currentPayWayTranId })
    });
    const data = await res.json();
    if (data && data.paid) {
      clearInterval(paywayPollInterval);
      clearInterval(paywayCountdownInterval);
      showAbaPaymentSuccess(data);
    } else {
      showToast(data.message || 'បរាជ័យក្នុងការធ្វើតេស្តស្កេន', 'error');
    }
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

function cancelAbaPayment() {
  clearInterval(paywayPollInterval);
  if (paywayEventSource) { paywayEventSource.close(); paywayEventSource = null; }
  clearInterval(paywayCountdownInterval);
  currentPayWayTranId = null;

  const planPicker = document.getElementById('abaPlanPickerSection');
  const qrDisplay = document.getElementById('abaQrDisplaySection');
  const successSec = document.getElementById('abaSuccessSection');

  if (planPicker) planPicker.style.display = 'block';
  if (qrDisplay) qrDisplay.style.display = 'none';
  if (successSec) successSec.style.display = 'none';
}

function copyAbaSuccessKey() {
  const input = document.getElementById('abaSuccessKeyInput');
  if (!input) return;
  const key = input.value.trim();

  const lbl = document.getElementById('copySuccessKeyLabel');
  const icon = document.getElementById('copySuccessKeyIcon');

  const onCopied = () => {
    if (lbl) lbl.textContent = 'Copied!';
    if (icon) icon.textContent = 'check';
    showToast('បានចម្លង License Key ជោគជ័យ!', 'success');
    setTimeout(() => {
      if (lbl) lbl.textContent = 'Copy Key';
      if (icon) icon.textContent = 'content_copy';
    }, 2500);
  };

  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(key).then(onCopied).catch(() => {
      input.select();
      document.execCommand('copy');
      onCopied();
    });
  } else {
    input.select();
    document.execCommand('copy');
    onCopied();
  }
}

function finishAbaPaymentSuccess() {
  cancelAbaPayment();
  closeLicenseModal();
  checkLicenseStatus();
}

// ─── ABA PayWay Settings (Admin Config) ─────────────────────────────────────

async function loadPaywayConfig() {
  try {
    const res = await fetch('/api/payway/config');
    const data = await res.json();

    const bAcc = document.getElementById('cfgBakongAccountId');
    if (bAcc && data.bakong) bAcc.value = data.bakong.account_id || '';
    const bName = document.getElementById('cfgBakongMerchantName');
    if (bName && data.bakong) bName.value = data.bakong.merchant_name || 'TAIKRY MOVIES';
    const bCur = document.getElementById('cfgBakongCurrency');
    if (bCur && data.bakong) bCur.value = data.bakong.currency || 'USD';
    const bUrl = document.getElementById('cfgBakongBaseUrl');
    if (bUrl && data.bakong) bUrl.value = (data.bakong.base_url && data.bakong.base_url !== 'https://api-bakong.nbc.gov.kh/v1') ? data.bakong.base_url : '';
    const bHint = document.getElementById('cfgBakongTokenHint');
    if (bHint && data.bakong) {
      bHint.textContent = data.bakong.has_token
        ? `ស្ថានភាព៖ បានកំណត់រួច (Masked: ${data.bakong.token_masked})`
        : 'ស្ថានភាព៖ មិនទាន់កំណត់ (សូមបញ្ចូល Bakong Developer Token)';
      bHint.style.color = data.bakong.has_token ? '#10b981' : '#f59e0b';
    }

    const mIdInput = document.getElementById('cfgPaywayMerchantId');
    if (mIdInput) mIdInput.value = data.merchant_id || '';

    const hint = document.getElementById('cfgApiKeyStatusHint');
    if (hint) {
      const abaOk = data.aba_payway ? data.aba_payway.has_credentials : data.has_credentials;
      hint.textContent = abaOk ?
        `ស្ថានភាព៖ បានកំណត់រួច (Masked: ${data.api_key_masked})` :
        'ស្ថានភាព៖ មិនទាន់កំណត់ (ប្រើ Bakong KHQR ឬ Demo Mode)';
      hint.style.color = abaOk ? '#10b981' : '#f59e0b';
    }

    if (data.is_sandbox) {
      const radSand = document.getElementById('envRadioSandbox');
      if (radSand) radSand.checked = true;
    } else {
      const radLive = document.getElementById('envRadioLive');
      if (radLive) radLive.checked = true;
    }

    if (data.pricing) {
      const p30 = document.getElementById('cfgPrice30');
      const p365 = document.getElementById('cfgPrice365');
      const p0 = document.getElementById('cfgPrice0');
      if (p30 && data.pricing['30']) p30.value = data.pricing['30'];
      if (p365 && data.pricing['365']) p365.value = data.pricing['365'];
      if (p0 && data.pricing['0']) p0.value = data.pricing['0'];

      // Also update plan displays
      const dp30 = document.getElementById('displayPrice30');
      const dp365 = document.getElementById('displayPrice365');
      const dp0 = document.getElementById('displayPrice0');
      if (dp30 && data.pricing['30']) dp30.textContent = Number(data.pricing['30']).toFixed(2);
      if (dp365 && data.pricing['365']) dp365.textContent = Number(data.pricing['365']).toFixed(2);
      if (dp0 && data.pricing['0']) dp0.textContent = Number(data.pricing['0']).toFixed(2);
      onAbaPlanSelected(currentAbaPlanDays);
    }
  } catch (err) {
    console.warn('[PayWay] Failed to load config:', err);
  }
}

async function savePaywayConfigFromUI() {
  const bakongAccountId = document.getElementById('cfgBakongAccountId')?.value.trim() || '';
  const bakongToken = document.getElementById('cfgBakongToken')?.value.trim() || '';
  const bakongMerchantName = document.getElementById('cfgBakongMerchantName')?.value.trim() || 'TAIKRY MOVIES';
  const bakongCurrency = document.getElementById('cfgBakongCurrency')?.value.trim() || 'USD';
  const bakongBaseUrl = document.getElementById('cfgBakongBaseUrl')?.value.trim() || '';

  const mId = document.getElementById('cfgPaywayMerchantId')?.value.trim() || '';
  const aKey = document.getElementById('cfgPaywayApiKey')?.value.trim() || '';
  const isSandbox = document.getElementById('envRadioSandbox')?.checked ?? true;

  const price30 = parseFloat(document.getElementById('cfgPrice30')?.value || '5.0');
  const price365 = parseFloat(document.getElementById('cfgPrice365')?.value || '30.0');
  const price0 = parseFloat(document.getElementById('cfgPrice0')?.value || '50.0');

  const btn = document.getElementById('btnSavePaywayConfig');
  const statusLbl = document.getElementById('savePaywayStatus');
  if (btn) btn.disabled = true;
  if (statusLbl) statusLbl.textContent = 'កំពុងរក្សាទុក...';

  try {
    const res = await fetch('/api/payway/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        bakong_account_id: bakongAccountId,
        bakong_token: bakongToken || 'KEEP',
        bakong_merchant_name: bakongMerchantName,
        bakong_currency: bakongCurrency,
        bakong_base_url: bakongBaseUrl,
        merchant_id: mId,
        api_key: aKey || 'KEEP',
        is_sandbox: isSandbox,
        pricing: {
          '30': price30,
          '365': price365,
          '0': price0
        }
      })
    });
    const data = await res.json();
    if (res.ok) {
      if (statusLbl) statusLbl.textContent = 'រក្សាទុកជោគជ័យ! ✓';
      showToast('បានរក្សាទុកការកំណត់ ABA PayWay ជោគជ័យ!', 'success');
      loadPaywayConfig();
      setTimeout(() => {
        if (statusLbl) statusLbl.textContent = '';
      }, 3000);
    } else {
      throw new Error(data.detail || 'Failed to save');
    }
  } catch (err) {
    showToast(`Error: ${err.message}`, 'error');
    if (statusLbl) statusLbl.textContent = 'បរាជ័យ';
  } finally {
    if (btn) btn.disabled = false;
  }
}

function toggleApiKeyVisibility() {
  const input = document.getElementById('cfgPaywayApiKey');
  const icon = document.getElementById('eyeIcon');
  if (!input) return;
  if (input.type === 'password') {
    input.type = 'text';
    if (icon) icon.textContent = 'visibility_off';
  } else {
    input.type = 'password';
    if (icon) icon.textContent = 'visibility';
  }
}

function copyMachineHwid() {
  const input = document.getElementById('machineHwidInput');
  if (!input) return;
  const hwid = input.value.trim();
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(hwid).then(() => {
      showHwidCopied();
    }).catch(() => {
      fallbackCopy(input);
    });
  } else {
    fallbackCopy(input);
  }
}

function fallbackCopy(input) {
  input.select();
  document.execCommand('copy');
  showHwidCopied();
}

function showHwidCopied() {
  const lbl = document.getElementById('copyHwidLabel');
  const icon = document.getElementById('copyHwidIcon');
  if (lbl) lbl.textContent = 'Copied!';
  if (icon) icon.textContent = 'check';
  showToast('បានចម្លងលេខ HWID ជោគជ័យ! សូមផ្ញើទៅកាន់ Admin តាម Telegram', 'success');
  setTimeout(() => {
    if (lbl) lbl.textContent = 'Copy';
    if (icon) icon.textContent = 'content_copy';
  }, 2500);
}

async function submitActivateLicense() {
  const input = document.getElementById('licenseKeyInput');
  if (!input) return;
  const key = input.value.trim();
  if (!key) {
    showToast('សូមបញ្ចូល License Key ជាមុនសិន!', 'error');
    return;
  }

  const btn = document.getElementById('btnActivateLicense');
  if (btn) btn.disabled = true;

  try {
    const res = await fetch('/api/license/activate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key, hwid: cachedLicenseStatus?.hwid || '' })
    });
    const data = await res.json();
    if (data && data.success) {
      showToast(data.message || 'បានដោះសោ VIP ជោគជ័យ!', 'success');
      input.value = '';
      checkLicenseStatus();
    } else {
      showToast(data.message || 'Key មិនត្រឹមត្រូវ!', 'error');
    }
  } catch (err) {
    showToast('បរាជ័យក្នុងការភ្ជាប់ទៅកាន់ Server', 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

// ─── Unified Website Auth, Live User Counter & Free 3-Day Trial ──────────────
let webEmailMode = 'register';
let webGoogleEnabled = false;
let webTelegramEnabled = false;
let webTelegramBot = '';

function updateWebStatsUI(s) {
  if (!s) return;
  const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = Number(v || 0).toLocaleString(); };
  set('webStatOnline', s.online_users ?? 1);
  set('webStatUsers', s.total_users ?? 0);
  set('webStatSold', s.paid_orders ?? 0);
  set('webStatTrials', s.trial_claims ?? 0);
  set('webStatVisits', s.total_visits ?? 0);
}

async function webPingStats(isPageview = false) {
  try {
    const res = await fetch('/api/stats/ping', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pageview: isPageview })
    });
    if (res.ok) updateWebStatsUI(await res.json());
  } catch (e) {}
}

function webStartStatsStream() {
  if (!window.EventSource) return;
  try {
    const es = new EventSource('/api/stats/stream');
    es.addEventListener('stats', (ev) => {
      try { updateWebStatsUI(JSON.parse(ev.data)); } catch (e) {}
    });
  } catch (e) {}
}

async function webLoadAuthState() {
  try {
    const res = await fetch('/api/auth/me');
    if (!res.ok) return;
    const data = await res.json();
    webGoogleEnabled = !!data.google_login_enabled;
    webTelegramEnabled = !!data.telegram_login_enabled;
    webTelegramBot = data.telegram_bot_username || '';
    const outEl = document.getElementById('webAuthLoggedOut');
    const inEl = document.getElementById('webAuthLoggedIn');
    const badge = document.getElementById('webUserBadge');
    if (data.authenticated && data.user) {
      if (outEl) outEl.style.display = 'none';
      if (inEl) inEl.style.display = 'flex';
      const label = data.user.name || data.user.email || (data.user.username ? `@${data.user.username}` : data.user.user_id);
      if (badge) badge.textContent = `👤 ${label}`;
    } else {
      if (outEl) outEl.style.display = 'flex';
      if (inEl) inEl.style.display = 'none';
    }
  } catch (e) {}
}

function openWebEmailAuthModal(mode = 'register') {
  switchWebEmailTab(mode);
  const err = document.getElementById('webEmailAuthErr');
  if (err) err.textContent = '';
  const m = document.getElementById('webEmailAuthModal');
  if (m) m.style.display = 'flex';
}
function closeWebEmailAuthModal() {
  const m = document.getElementById('webEmailAuthModal');
  if (m) m.style.display = 'none';
}
function switchWebEmailTab(mode) {
  webEmailMode = mode === 'login' ? 'login' : 'register';
  const isReg = webEmailMode === 'register';
  const nw = document.getElementById('webAuthNameWrap');
  if (nw) nw.style.display = isReg ? 'block' : 'none';
  const btn = document.getElementById('btnWebEmailSubmit');
  if (btn) btn.textContent = isReg ? 'ចុះឈ្មោះឥឡូវនេះ' : 'ចូលគណនី';
}
async function submitWebEmailAuth() {
  const name = document.getElementById('webAuthName')?.value.trim() || '';
  const email = document.getElementById('webAuthEmail')?.value.trim() || '';
  const password = document.getElementById('webAuthPass')?.value || '';
  const err = document.getElementById('webEmailAuthErr');
  if (err) err.textContent = '';
  try {
    const url = webEmailMode === 'register' ? '/api/auth/register' : '/api/auth/login';
    const body = webEmailMode === 'register' ? { name, email, password } : { email, password };
    const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.detail || 'Authentication failed');
    if (data.stats) updateWebStatsUI(data.stats);
    closeWebEmailAuthModal();
    await webLoadAuthState();
    showToast(webEmailMode === 'register' ? 'ចុះឈ្មោះគណនីជោគជ័យ!' : 'ចូលគណនីជោគជ័យ!', 'success');
  } catch (e) {
    if (err) err.textContent = e.message;
  }
}

function startWebGoogleLogin() {
  if (!webGoogleEnabled) {
    showToast('សូមកំណត់ GOOGLE_CLIENT_ID & SECRET លើ Render Environment ជាមុនសិន', 'error');
    return;
  }
  window.location.href = '/auth/google/login';
}

function openWebTelegramModal() {
  if (!webTelegramEnabled || !webTelegramBot) {
    showToast('សូមកំណត់ TELEGRAM_BOT_TOKEN លើ Render Environment ជាមុនសិន', 'error');
    return;
  }
  const box = document.getElementById('webTelegramWidgetBox');
  if (box) {
    box.innerHTML = '';
    const s = document.createElement('script');
    s.async = true;
    s.src = 'https://telegram.org/js/telegram-widget.js?22';
    s.setAttribute('data-telegram-login', webTelegramBot);
    s.setAttribute('data-size', 'large');
    s.setAttribute('data-onauth', 'onWebTelegramAuth(user)');
    s.setAttribute('data-request-access', 'write');
    box.appendChild(s);
  }
  const m = document.getElementById('webTelegramModal');
  if (m) m.style.display = 'flex';
}
function closeWebTelegramModal() {
  const m = document.getElementById('webTelegramModal');
  if (m) m.style.display = 'none';
}
async function onWebTelegramAuth(user) {
  try {
    const res = await fetch('/auth/telegram/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(user)
    });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.detail || 'Telegram login failed');
    closeWebTelegramModal();
    await webLoadAuthState();
    webPingStats(false);
    showToast('ចូលគណនី Telegram ជោគជ័យ!', 'success');
  } catch (e) {
    showToast(e.message, 'error');
  }
}

async function webLogout() {
  await fetch('/api/auth/logout', { method: 'POST' });
  await webLoadAuthState();
  showToast('បានចាកចេញពីគណនី', 'info');
}

async function openWebMyKeysModal() {
  const m = document.getElementById('webMyKeysModal');
  const list = document.getElementById('webMyKeysList');
  if (m) m.style.display = 'flex';
  if (list) list.innerHTML = 'កំពុងទាញយក...';
  try {
    const res = await fetch('/api/my/orders');
    const data = await res.json();
    const orders = data.orders || [];
    if (list) {
      list.innerHTML = orders.length
        ? orders.map(o => `<div style="padding:10px;border-bottom:1px solid rgba(255,255,255,0.08);">
            <div><strong>${o.plan_name}</strong> (${o.status}) • HWID: <code>${o.hwid}</code></div>
            <div>Key: <code>${o.license_key || '-'}</code> • Expires: ${o.expires_at || '-'}</div>
          </div>`).join('')
        : '<div style="color:#94a3b8;padding:12px;">មិនទាន់មានប្រវត្តិទិញ Key ទេ</div>';
    }
  } catch (e) {
    if (list) list.innerHTML = 'បរាជ័យក្នុងការទាញយក';
  }
}
function closeWebMyKeysModal() {
  const m = document.getElementById('webMyKeysModal');
  if (m) m.style.display = 'none';
}

async function claimFreeTrialFromWebUI() {
  const btn = document.getElementById('btnWebClaimTrial');
  if (btn) btn.disabled = true;
  try {
    if (!cachedLicenseStatus) await checkLicenseStatus();
    const hwid = cachedLicenseStatus?.hwid || document.getElementById('machineHwidInput')?.value?.trim() || '';
    const res = await fetch('/api/trial/claim', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ hwid })
    });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.detail || 'មិនអាចទទួល Free Trial បានទេ');
    // Activate immediately on current server
    await fetch('/api/license/activate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key: data.key })
    });
    const planPicker = document.getElementById('abaPlanPickerSection');
    const qrDisplay = document.getElementById('abaQrDisplaySection');
    if (planPicker) planPicker.style.display = 'none';
    if (qrDisplay) qrDisplay.style.display = 'none';
    showAbaPaymentSuccess(data);
    webPingStats(false);
  } catch (err) {
    showToast(err.message, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

window.openWebEmailAuthModal = openWebEmailAuthModal;
window.closeWebEmailAuthModal = closeWebEmailAuthModal;
window.switchWebEmailTab = switchWebEmailTab;
window.submitWebEmailAuth = submitWebEmailAuth;
window.startWebGoogleLogin = startWebGoogleLogin;
window.openWebTelegramModal = openWebTelegramModal;
window.closeWebTelegramModal = closeWebTelegramModal;
window.onWebTelegramAuth = onWebTelegramAuth;
window.webLogout = webLogout;
window.openWebMyKeysModal = openWebMyKeysModal;
window.closeWebMyKeysModal = closeWebMyKeysModal;
window.claimFreeTrialFromWebUI = claimFreeTrialFromWebUI;

document.addEventListener('DOMContentLoaded', () => {
  webLoadAuthState();
  webPingStats(true);
  webStartStatsStream();
  setInterval(() => webPingStats(false), 30000);
});

// Global window attachments
window.openLicenseModal = openLicenseModal;
window.closeLicenseModal = closeLicenseModal;
window.switchLicenseTab = switchLicenseTab;
window.createAbaPayment = createAbaPayment;
window.simulateCurrentAbaPayment = simulateCurrentAbaPayment;
window.cancelAbaPayment = cancelAbaPayment;
window.copyAbaSuccessKey = copyAbaSuccessKey;
window.finishAbaPaymentSuccess = finishAbaPaymentSuccess;
window.savePaywayConfigFromUI = savePaywayConfigFromUI;
window.toggleApiKeyVisibility = toggleApiKeyVisibility;
window.copyMachineHwid = copyMachineHwid;
window.submitActivateLicense = submitActivateLicense;
window.onAbaPlanSelected = onAbaPlanSelected;



