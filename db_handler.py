import sqlite3
import os
from typing import List, Dict
from datetime import datetime
import config

IIB_DB_PATH = config.IIB_DB_PATH
SAVE_DIR = config.SAVE_DIR
ALL_SCAN_DIRS = config.ALL_SCAN_DIRS

def _path_to_url(path: str) -> str:
    base = config.BASE_DATA_DIR
    if path.startswith(base):
        return "/Data" + path[len(base):].replace("\\", "/")
    return path

def get_all_physical_images():
    """物理ファイルをスキャン。
    (ファイル名, サイズ) をキーにして、異なるディレクトリにある同一ファイルを1つとして扱う。
    """
    # (lowercase_filename, filesize) -> First encountered full path
    unique_files = {}
    saved_real = os.path.realpath(SAVE_DIR).lower()

    for d in ALL_SCAN_DIRS:
        if not os.path.exists(d):
            continue
        for root, _, fnames in os.walk(d):
            for f in fnames:
                if not f.lower().endswith((".png", ".jpg", ".webp")):
                    continue
                full = os.path.join(root, f)
                try:
                    # (ファイル名, サイズ) をキーにする（実質的な同一性確認）
                    size = os.path.getsize(full)
                    key = (f.lower(), size)
                    if key not in unique_files:
                        unique_files[key] = full
                except Exception:
                    pass
    
    # 後続処理との互換性のために {realpath_lower: original_path} の辞書に変換
    results = {}
    for path in unique_files.values():
        results[os.path.realpath(path).lower()] = path
        
    return results, saved_real

def _get_saved_filenames() -> set:
    """Savedフォルダ内のファイル名set（小文字）"""
    saved = set()
    if os.path.exists(SAVE_DIR):
        for root, _, files in os.walk(SAVE_DIR):
            for f in files:
                if f.lower().endswith((".png", ".jpg", ".webp")):
                    saved.add(f.lower())
    return saved

def _get_custom_tags_for_existing_images(existing_realpaths_lower: set) -> Dict:
    """DB から custom タグ付き画像を取得し、物理存在するもののみ返す。
    
    Args:
        existing_realpaths_lower: realpathの小文字set
    Returns:
        {realpath_lower: {id, path, date, tag_ids}}
    """
    if not os.path.exists(IIB_DB_PATH):
        return {}
    with sqlite3.connect(IIB_DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT image.id, image.path, image.date, GROUP_CONCAT(it.tag_id) as tag_ids
            FROM image
            INNER JOIN image_tag it ON image.id = it.image_id
            INNER JOIN tag ON it.tag_id = tag.id AND tag.type = 'custom'
            GROUP BY image.id
        """)
        rows = cursor.fetchall()
    result = {}
    for img_id, path, date, tag_ids in rows:
        # DB pathもrealpath解決してマッチ
        try:
            norm_path = path.replace("/", "\\")
            real = os.path.realpath(norm_path).lower()
            if real in existing_realpaths_lower:
                result[real] = {"id": img_id, "path": path, "date": date, "tag_ids": tag_ids}
        except Exception:
            pass
    return result

def get_statistics() -> Dict:
    physical, saved_real = get_all_physical_images()

    saved_filenames = _get_saved_filenames()

    # Savedフォルダ以外のファイル（realpathでSavedを判断）
    non_saved = {real: path for real, path in physical.items() if not real.startswith(saved_real)}

    # DB から custom タグがついている物理存在ファイル
    tagged_map = _get_custom_tags_for_existing_images(set(non_saved.keys()))

    tagged_paths = set(tagged_map.keys())

    # タグあり・未Saved
    saved_filenames = _get_saved_filenames() # 小文字を想定
    tagged_unsaved = []
    for real, path in non_saved.items():
        if real in tagged_paths:
            original_fname = os.path.basename(path).lower()
            date_folder = os.path.basename(os.path.dirname(path))
            target_fname = f"{date_folder}_{original_fname}".lower()
            # 物理的にSavedディレクトリ内にあるか、それとも移動済みの名前(target_fname)がSavedディレクトリ内にあるか
            if target_fname not in saved_filenames:
                 tagged_unsaved.append(path)

    # 最古のuntaggedの日付
    oldest = None
    untagged_paths = [path for real, path in non_saved.items() if real not in tagged_paths]
    if untagged_paths:
        dates = []
        for f in untagged_paths:
            try:
                dates.append(datetime.fromtimestamp(os.path.getmtime(f)))
            except Exception:
                pass
        if dates:
            oldest = min(dates)

    return {
        'total': len(non_saved),
        'untagged': len(untagged_paths),
        'tagged_unsaved': len(tagged_unsaved),
        'saved': len(saved_filenames),
        'oldest_untagged': oldest.strftime('%Y-%m-%d %H:%M') if oldest else 'なし'
    }

def get_tagged_items_for_batch() -> List[Dict]:
    """Batch Processing 用にタグ付き画像を全件取得。"""
    physical, saved_real = get_all_physical_images()
    saved_filenames = _get_saved_filenames() # ALL_SCAN_DIRSにSavedが入っているので、物理スキャンに含まれるSavedをそのまま取得
    
    # 全物理ファイル（Saved以外の実体）
    non_saved_physical = {real: path for real, path in physical.items() if not real.startswith(saved_real)}
    
    # DBからタグ情報を取得 (realpathマッチング)
    tagged_map = _get_custom_tags_for_existing_images(set(non_saved_physical.keys()))
    
    result = []
    # saved_filenames は Saved フォルダ内の生のファイル名（小文字）
    
    for real_path, item in tagged_map.items():
        actual_path = non_saved_physical[real_path]
        original_fname = os.path.basename(actual_path).lower()
        
        # 保存時の名前形式 (datefolder_filename.png) を用いて、既に保存済みか判定
        date_folder = os.path.basename(os.path.dirname(actual_path))
        target_fname = f"{date_folder}_{original_fname}".lower()
        
        if target_fname in saved_filenames:
            continue
            
        result.append({
            "image_id": item["id"],
            "full_path": actual_path,     # 物理的に存在するパス
            "date": item["date"],
            "tag_ids": item["tag_ids"],
            "filename": original_fname
        })
    
    # 日付順
    result.sort(key=lambda x: x["date"])
    return result

def get_gallery_images(category: str, offset: int, limit: int) -> List[Dict]:
    physical, saved_real = get_all_physical_images()
    saved_filenames = _get_saved_filenames()

    non_saved = {real: path for real, path in physical.items() if not real.startswith(saved_real)}
    tagged_map = _get_custom_tags_for_existing_images(set(non_saved.keys()))
    tagged_paths = set(tagged_map.keys())

    if category == 'total':
        files = list(non_saved.values())

    elif category == 'untagged':
        files = [path for real, path in non_saved.items() if real not in tagged_paths]

    elif category == 'tagged_unsaved':
        files = [
            path for real, path in non_saved.items()
            if real in tagged_paths and os.path.basename(path).lower() not in saved_filenames
        ]

    elif category == 'saved':
        files = [path for real, path in physical.items() if real.startswith(saved_real)]

    else:
        files = []

    files.sort(key=lambda x: os.path.getmtime(x), reverse=True)
    paginated = files[offset:offset + limit]
    return [
        {
            "url": _path_to_url(f),
            "date": datetime.fromtimestamp(os.path.getmtime(f)).strftime("%Y-%m-%d %H:%M")
        }
        for f in paginated
    ]

def get_all_images() -> List[Dict]:
    """後方互換のため残す"""
    if not os.path.exists(IIB_DB_PATH):
        return []
    with sqlite3.connect(IIB_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT image.id, image.path, image.date,
                   GROUP_CONCAT(custom_tags.tag_id) as tag_ids
            FROM image
            LEFT JOIN (
                SELECT image_id, tag_id FROM image_tag
                INNER JOIN tag ON image_tag.tag_id = tag.id AND tag.type = 'custom'
            ) custom_tags ON image.id = custom_tags.image_id
            GROUP BY image.id
            ORDER BY image.date DESC
        """)
        return [dict(r) for r in cursor.fetchall()]