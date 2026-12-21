# -*- coding: utf-8 -*-
"""
Data provider for the Sportschau app api (menu, categories, videos)

All answers are kept in a file cache (<profile>/cache) for the cache time of the
settings (minutes). The first call of a day clears the whole cache.

SPDX-License-Identifier: MIT
"""

import datetime
import numbers
import os
from ckfw import utils as pyUtils
from ckfw.cache import Cache, Store
from ckfw.webResource import CachedHttpError, HTTPError, Loader


class DpSportschau(object):
    """
    Loads and parses the Sportschau api.

    Results are lists of dicts:
        folder: {'name', 'type': 'C' (subcategory) or the api type (menu), 'href'}
        video:  {'name', 'type': 'P', 'href' (video url), 'description', 'image',
                 'pubDate' (epoch seconds), 'duration' (seconds), 'date', 'topTitle'}
    """

    DEFAULT_CACHE_MINUTES = 60
    CACHE_SETTING = 'cacheTime'
    CACHE_DIR = 'cache'
    # key in the store (<profile>/data) with the date of the last daily clear
    CLEARED_ON_KEY = 'cacheClearedOn'
    NS = {'app': 'http://www.wdr.de/rss/1.0/modules/app/1.0/', 'mp': 'http://www.wdr.de/rss/1.0/modules/mp'}

    def __init__(self, pAddon):
        """
        Args:
            pAddon(Kodi): the addon (logger, settings, profile folder, progress dialog)
        """
        self._addon = pAddon
        self.logger = pAddon.createLogger('DpSportschau')
        self.abortHook = pAddon.getAbortHook()
        self.profilePath = pAddon.getAddonDataPath()
        self.kodiPG = pAddon.getProgressDialog()
        self.cacheTime = self._cacheTimeSetting()
        self._removeOldCache()
        # no autoCleanup: the daily clear removes everything anyway
        self.cache = Cache(cacheTime=self.cacheTime, subdir=self.CACHE_DIR, baseDir=self.profilePath,
                           autoCleanup=False)
        self._clearCacheOnNewDay()
        # cache time 0: load always, keep nothing
        self.loader = Loader(pAddon, self.cache if self.cacheTime > 0 else None, pAge=self.cacheTime)
        #
        self.apiUrlMenu = 'https://exporte.wdr.de/SportschauNextServer/menu'
        #

    ## cache

    def _cacheTimeSetting(self):
        """ Cache time of the settings in seconds (minutes there); 0: no cache """
        value = self._addon.getSetting(self.CACHE_SETTING, self.DEFAULT_CACHE_MINUTES)
        minutes = pyUtils.int_or_none(value)
        if minutes is None:
            self.logger.error('invalid cache time {!r}, using {} minutes', value, self.DEFAULT_CACHE_MINUTES)
            minutes = self.DEFAULT_CACHE_MINUTES
        return max(0, minutes) * 60

    def _removeOldCache(self):
        """ Version 1.0.x kept <md5>.cache files in the profile folder: delete them once """
        if os.path.isdir(os.path.join(self.profilePath, self.CACHE_DIR)):
            return
        try:
            names = os.listdir(self.profilePath)
        except OSError:
            return
        for name in names:
            if name.endswith('.cache'):
                pyUtils.file_remove(os.path.join(self.profilePath, name))

    def _clearCacheOnNewDay(self):
        """ The first call of a day (local date) clears the whole cache """
        today = datetime.date.today().isoformat()
        store = Store(baseDir=self.profilePath)
        if store.get(self.CLEARED_ON_KEY) == today:
            return
        self.clearCache()
        store.set(self.CLEARED_ON_KEY, today)

    def clearCache(self):
        """ Delete all cached answers (remembered http errors included) """
        self.cache.clearAll()
        self.logger.info('cache cleared')

    ## pages

    def getRoot(self):
        """ The categories of the main menu (folder dicts) """
        self.logger.debug('getRoot')
        rs = []
        self.kodiPG.create()
        try:
            url = self.apiUrlMenu
            self.logger.debug('url {}', url)
            data = self.loader.loadJson(url)
            rootItems = pyUtils.extractJsonValue(data, 'items')
            if rootItems:
                # items[0] is the start page, items[1] holds the categories
                categoryItems = pyUtils.extractJsonValue(rootItems, 1, 'items') or []
                for item in categoryItems:
                    rs.append(self._processItem(item))
        except Exception as err:
            self.logger.error('getRoot {}', err)
            raise
        finally:
            self.kodiPG.close()
        return rs

    def _processItem(self, pItem):
        """ A category of the main menu as folder dict """
        rs = {
            'url': pyUtils.extractJsonValue(pItem, 'url'),
            'name': pyUtils.extractJsonValue(pItem, 'name'),
            'path': pyUtils.extractJsonValue(pItem, 'path'),
            'pos': pyUtils.extractJsonValue(pItem, 'position'),
            'type': pyUtils.extractJsonValue(pItem, '_links', 'target', 'type'),
            'href': pyUtils.extractJsonValue(pItem, '_links', 'target', 'href')
            }
        return rs

    def getSub(self, pUrl):
        """ A category: its subcategories (folder dicts), then its videos """
        self.logger.debug('getSub')
        rs = []
        self.kodiPG.create(30003)
        try:
            self.logger.debug('url {}', pUrl)
            data = self.loader.loadJson(pUrl)
            subCategories = pyUtils.extractJsonValue(data, 'subCategories')
            if subCategories:
                for item in subCategories:
                    rs.append(self._processSubcategory(pyUtils.extractJsonValue(item, '_links', 'target')))
            #
            items = pyUtils.extractJsonValue(data, 'items')
            rs += self._processTeasers(items)
        except Exception as err:
            self.logger.error('getSub {}', err)
            raise
        finally:
            self.kodiPG.close()
        return rs

    def _processSubcategory(self, pItem):
        """ A subcategory (competition) as folder dict """
        rs = {
            'name': pyUtils.extractJsonValue(pItem, 'title'),
            'type': 'C',
            'href': pyUtils.extractJsonValue(pItem, 'href')
            }
        return rs

    def getPage(self, pUrl):
        """ The videos of a subcategory (its news page if there is one) """
        self.logger.debug('getPage')
        rs = []
        self.kodiPG.create()
        try:
            self.logger.debug('url {}', pUrl)
            data = self.loader.loadJson(pUrl)
            simpleMenu = pyUtils.extractJsonValue(data, 'content', 'item', 0, '_links', 'news', 'href')
            #
            if simpleMenu:
                self.logger.debug('simpleMenu[0] url {}', simpleMenu)
                data = self.loader.loadJson(simpleMenu)

            items = pyUtils.extractJsonValue(data, 'items')
            rs += self._processTeasers(items)
        except Exception as err:
            self.logger.error('getPage {}', err)
            raise
        finally:
            self.kodiPG.close()
        return rs

    ## videos

    def _processTeasers(self, items):
        """
        The videos of the teaser groups (items[].teasers[]), other teasers are skipped.
        A teaser that cannot be read is logged and skipped. Each video gets the title
        of its group as topTitle (a group without title keeps the one before).
        """
        rs = []
        topTitle = None
        if items:
            for item in items:
                topTitle = pyUtils.extractJsonValue(item, 'title') or topTitle
                teasers = pyUtils.extractJsonValue(item, 'teasers')
                if teasers:
                    for teaser in teasers:
                        dokumenttyp = pyUtils.extractJsonValue(teaser, 'dokumenttyp')
                        topMediaType = pyUtils.extractJsonValue(teaser, 'topMediaType')
                        mediaType = pyUtils.extractJsonValue(teaser, 'mediaCategory')
                        try:
                            if dokumenttyp == 'video' or mediaType == 'video':
                                # the video is in the json
                                tData = self._processTeaser(teaser)
                            elif topMediaType == 'video':
                                # an article with a video: the data is in the avlink xml
                                tData = self._processTopMediaType(teaser)
                            else:
                                continue
                            tData['topTitle'] = topTitle
                            rs.append(tData)
                        except CachedHttpError as err:
                            self.logger.debug('_processTeasers skipped {}', err)
                        except HTTPError as err:
                            # e.g. 404: the video was removed by the station, the list is still fine
                            self.logger.warning('_processTeasers skipped {} {}', err, pyUtils.extractJsonValue(teaser, 'app', 'avlink'))
                        except Exception as err:
                            self.logger.error('_processTeasers {}', err)
        return rs

    def _processTeaser(self, pItem):
        """ A video teaser (video data in the json) as video dict """
        jsonVideoElement = pyUtils.json_loads(pyUtils.extractJsonValue(pItem, 'app', 'playerMediaCollection'))
        # a livestream shows its start, pubDate is when the page was published
        pubDate = pyUtils.extractJsonValue(pItem, 'livestreamstart')  # milliseconds
        if not isinstance(pubDate, numbers.Real):
            pubDate = pyUtils.extractJsonValue(pItem, 'pubDate')  # milliseconds
        rs = {
            'name': pyUtils.extractJsonValue(pItem, 'title'),
            'pubDate': pubDate / 1000 if isinstance(pubDate, numbers.Real) else None,
            'duration': pyUtils.int_or_none(pyUtils.extractJsonValue(pItem, 'app', 'duration')),
            'date': pyUtils.extractJsonValue(pItem, 'app', 'beitragszeit'),
            'type': 'P',
            'description': pyUtils.extractJsonValue(pItem, 'description'),
            'image': pyUtils.extractJsonValue(pItem, 'image', 'images', 0, 'imageUrl'),
            'href': self._extractVideo(jsonVideoElement)
            }
        return rs

    def _processTopMediaType(self, pItem):
        """ An article with a video (teaser with app.avlink to a rss xml) as video dict """
        avLink = pyUtils.extractJsonValue(pItem, 'app', 'avlink')
        tree = pyUtils.xml_fromstring(self.loader.loadText(avLink, pCacheHttpError=True))
        jsonVideoElement = pyUtils.json_loads(self._text(tree, './/item/app:playerMediaCollection'))
        # app:stand e.g. '2026-12-17T16:25:36 +0100'
        epoch = pyUtils.epoch_or_none(self._text(tree, './/item/app:stand'), '%Y-%m-%dT%H:%M:%S %z')
        description = self._text(tree, './/item/description')
        if description is None:
            description = self._text(tree, './/channel/description')
        rs = {
            'name': self._text(tree, './/item/title'),
            'pubDate': epoch,
            'duration': pyUtils.int_or_none(self._text(tree, './/item/app:duration')),
            'date': epoch,
            'type': 'P',
            'description': description,
            'image': self._text(tree, './/item/mp:image/mp:data'),
            'href': self._extractVideo(jsonVideoElement)
            }
        return rs

    @staticmethod
    def _text(pTree, pPath):
        """ Text of the first element at pPath, None if missing """
        element = pTree.find(pPath, DpSportschau.NS)
        return element.text if element is not None else None

    @staticmethod
    def _extractVideo(pItem):
        """ Url of the media with the highest resolution (the first one of equal ones) """
        urls = pyUtils.extractJsonValue(pItem, 'streams', 0, 'media')
        best = None
        bestPx = -1
        for url in urls:
            try:
                px = int(pyUtils.extractJsonValue(url, 'maxHResolutionPx') or 0)
            except (TypeError, ValueError):
                px = 0
            if px > bestPx:
                best, bestPx = pyUtils.extractJsonValue(url, 'url'), px
        return best
