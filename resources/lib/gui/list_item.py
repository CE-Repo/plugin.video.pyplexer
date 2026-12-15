# -*- coding: utf-8 -*-

import copy
import json
from urllib.parse import quote
from urllib.parse import urlparse

from infotagger.listitem import ListItemInfoTag  # pylint: disable=import-error

from core.common import get_argv
from core.common import get_current_plugin_url
from core.constants import MODES
from core.logger import Logger
from core.strings import i18n
from core.strings import item_translate

LOG = Logger()

# Every listing that is fed by a Plex onDeck hub, either through one of the
# add-on's own Continue Watching modes or through a section's On Deck folder
ON_DECK_MODES = (
    str(MODES.CONTINUE_WATCHING),
    str(MODES.TVSHOWS_ON_DECK),
    str(MODES.MOVIES_ON_DECK),
    MODES.TXT_MOVIES_ON_DECK,
    MODES.TXT_TVSHOWS_ON_DECK,
)


def create_gui_item(context, item):
    if LOG.debug_enabled():
        # two json dumps per item, and a listing holds hundreds of them
        LOG.debug('Adding %s\n'
                  'Info Labels: %s\n'
                  'Extra: %s' %
                  (item.info_labels.get('title', i18n('Unknown')),
                   json.dumps(item.info_labels, indent=4),
                   json.dumps(item.extra, indent=4)))

    url = _get_url(item)
    LOG.debug('URL to use for listing: %s' % url)

    title = item_translate(item.info_labels.get('title', i18n('Unknown')),
                           item.extra.get('source'), item.is_folder)

    list_item = item.CONSTRUCTOR(title, offscreen=True)

    # Set the properties of the item, such as summary, name, season, etc
    _, info_labels = _get_info(item)

    is_folder = item.extra.get('type', 'video').lower() in ('file', 'folder')
    info_tag = ListItemInfoTag(list_item)
    if not is_folder:
        info_tag.set_info(info_labels)
        unique_ids = item.extra.get('unique_ids')
        if unique_ids:
            default_id = 'tmdb' if 'tmdb' in unique_ids else next(iter(unique_ids))
            info_tag.set_unique_ids(unique_ids, default_id)
    if (not context.settings.skip_flags() and
            not item.is_folder and
            item.extra.get('type', 'video').lower() == 'video'):
        # an empty part is left out rather than added as a blank stream
        stream_info = item.extra.get('stream_info', {})
        for stream_type in ('video', 'audio'):
            values = stream_info.get(stream_type)
            if values:
                info_tag.add_stream_info(stream_type, values)

    list_item.setArt(_get_art(item))

    if item.context_menu is not None:
        LOG.debug('Building Context Menus')
        list_item.addContextMenuItems(item.context_menu)

    item_properties = _get_properties(context, item)
    folder_url = _get_folder_url(item, url)
    if folder_url:
        item_properties['PyPlexer.FolderUrl'] = folder_url
    if (not item.is_folder and
            item.extra.get('type', 'video').lower() == 'video'):
        item_properties['PyPlexer.CanTranscode'] = 'true'
        item_properties['PyPlexer.PluginUrl'] = url
    item_properties = info_tag.set_resume_point(item_properties)

    list_item.setProperties(item_properties)

    if item.url.startswith('cmd:'):
        item.is_folder = False

    return url, list_item, item.is_folder


def _get_folder_url(item, item_url):
    if item.url.startswith('cmd:'):
        return ''

    if item.is_folder:
        return item_url

    return get_current_plugin_url()


def _get_url(item):
    path_mode = item.extra.get('path_mode')
    plugin_url = get_argv()[0]
    url_parts = urlparse(plugin_url)
    plugin_url = 'plugin://%s/' % url_parts.netloc
    if path_mode and '/' in path_mode:
        plugin_url += path_mode.rstrip('/') + '/'

    # Create the URL to pass to the item
    if not item.is_folder and item.extra['type'] == 'image':
        url = item.url
    elif item.url.startswith('http') or item.url.startswith('file'):
        url = '%s?url=%s&mode=%s' % (plugin_url, quote(item.url), item.extra.get('mode', 0))
    else:
        url = '%s?url=%s&mode=%s' % (plugin_url, item.url, item.extra.get('mode', 0))

    if item.extra.get('parameters'):
        parameters = item.extra.get('parameters').items()
        for argument, value in parameters:
            url = '%s&%s=%s' % (url, argument, quote(value))

    return url


def _get_info(item):
    info_type = item.extra.get('type', 'Video')
    info_labels = copy.deepcopy(item.info_labels)

    if info_type.lower() == 'folder' or info_type.lower() == 'file':
        info_type = 'Video'
    elif info_type.lower() == 'image':
        info_type = 'Picture'

    if info_type == 'Video':
        if not info_labels.get('plot'):
            info_labels['plot'] = u'\u2008'
        if not info_labels.get('plotoutline'):
            info_labels['plotoutline'] = u'\u2008'

    return info_type, info_labels


def _get_art(item):
    fanart = item.extra.get('fanart_image', '')
    fanarts = item.extra.get('fanart_images') or ([fanart] if fanart else [])
    landscape = item.extra.get('landscape', '')
    thumb = item.extra.get('thumb', '')
    banner = item.extra.get('banner', '')
    clearlogo = item.extra.get('clearlogo', '')
    poster = item.extra.get('season_thumb', '') or thumb

    # Only set art that actually exists so Kodi/the skin can fall back to its
    # native defaults (DefaultFolder.png, skin background, ...) for menu items
    art = {}
    for index, image in enumerate(fanarts[:5]):
        if image:
            art['fanart' if index == 0 else 'fanart%s' % index] = image
    if landscape:
        art['landscape'] = landscape
    if banner:
        art['banner'] = banner
    if clearlogo:
        # both names are in use, skins ask for one or the other
        art['clearlogo'] = clearlogo
        art['logo'] = clearlogo
    if thumb:
        art['thumb'] = thumb
        art['icon'] = thumb
    if poster:
        art['poster'] = poster
    elif not item.is_folder:
        art['poster'] = 'DefaultPoster.png'

    return art


def _is_on_deck_listing(context):
    """True while one of the Continue Watching / On Deck listings is built."""
    if str(context.params.get('mode', '')) in ON_DECK_MODES:
        return True

    # a library section's own On Deck folder is browsed by its Plex URL
    url = context.params.get('url') or ''
    return urlparse(url).path.rstrip('/').endswith('onDeck')


def _get_properties(context, item):
    item_properties = {}

    if item.extra.get('source') in ('movies', 'tvshows', 'tvseasons', 'tvepisodes'):
        media_id = str(item.extra.get('ratingKey', ''))
        if item.url and media_id and media_id != '0':
            item_properties['PyPlexer.ServerUrl'] = item.url
            item_properties['PyPlexer.MediaId'] = media_id
            item_properties['PyPlexer.CanMarkWatched'] = 'true'
            item_properties['PyPlexer.Watched'] = (
                'true' if int(item.info_labels.get('playcount', 0) or 0) > 0
                else 'false')
            # only items the server actually offers in a hub can be taken
            # out of it again, so the action stays hidden elsewhere
            if not item.is_folder and _is_on_deck_listing(context):
                item_properties['PyPlexer.OnDeck'] = 'true'

    # Context items added through ListItem.addContextMenuItems() always appear
    # in Kodi's main context menu. Expose the Watchlist data as properties so
    # addon.xml can place the action in the shared PyPlexer submenu instead.
    if item.extra.get('source') in ('movies', 'tvshows'):
        guid = item.extra.get('guid', '')
        rating_key = guid.rsplit('/', 1)[-1] if guid else ''
        if rating_key:
            item_properties['PyPlexer.WatchlistRatingKey'] = rating_key
            item_properties['PyPlexer.Watchlisted'] = (
                'true' if item.extra.get('watchlisted') else 'false')

    # Music related tags
    if item.extra.get('type', '').lower() == 'music':
        item_properties['Artist_Genre'] = item.info_labels.get('genre', '')
        item_properties['Artist_Description'] = item.extra.get('plot', '')
        item_properties['Album_Description'] = item.extra.get('plot', '')

    # For all end items
    if not item.is_folder:
        item_properties['IsPlayable'] = 'true'

        if item.extra.get('type', 'video').lower() == 'video':
            item_properties['TotalTime'] = int(item.extra.get('duration'))
            item_properties['ResumeTime'] = int(item.extra.get('resume'))

            if not context.settings.skip_flags():
                LOG.debug('Setting VrR as : %s' % item.extra.get('VideoResolution', ''))
                item_properties['VideoResolution'] = item.extra.get('VideoResolution', '')
                item_properties['VideoCodec'] = item.extra.get('VideoCodec', '')
                item_properties['AudioCodec'] = item.extra.get('AudioCodec', '')
                item_properties['AudioChannels'] = item.extra.get('AudioChannels', '')
                item_properties['VideoAspect'] = item.extra.get('VideoAspect', '')

    if item.extra.get('source') == 'tvshows' or item.extra.get('source') == 'tvseasons':
        # Then set the number of watched and unwatched, which will be displayed per season
        item_properties['TotalEpisodes'] = str(item.extra['TotalEpisodes'])
        item_properties['WatchedEpisodes'] = str(item.extra['WatchedEpisodes'])
        item_properties['UnWatchedEpisodes'] = str(item.extra['UnWatchedEpisodes'])
        total = int(item.extra['TotalEpisodes'] or 0)
        if total > 0:
            watched = min(int(item.extra['WatchedEpisodes'] or 0), total)
            item_properties['WatchedEpisodePercent'] = str(watched * 100 // total)
        # Kodi's own library hands skins the same property for a show
        if item.extra.get('TotalSeasons'):
            item_properties['TotalSeasons'] = str(item.extra['TotalSeasons'])

        # Hack to show partial flag for TV shows and seasons
        if item.extra.get('partialTV') == 1:
            item_properties['TotalTime'] = 100
            item_properties['ResumeTime'] = 50

    if item.extra.get('season_thumb', ''):
        item_properties['seasonThumb'] = item.extra.get('season_thumb', '')

    if item.url.startswith('cmd:'):
        item_properties['IsPlayable'] = 'false'

    mediatype = item.info_labels.get('mediatype')
    if mediatype:
        item_properties['content_type'] = mediatype + 's'

    if item.extra.get('hash'):
        item_properties['hash'] = item.extra['hash']

    return item_properties
