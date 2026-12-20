# -*- coding: utf-8 -*-
"""
Data provider for the Sportschau app api (menu, categories, videos)

SPDX-License-Identifier: MIT
"""

# pylint: disable=too-many-lines,line-too-long
import json
import os
import xml.etree.ElementTree as ET
try:
    from urllib.error import HTTPError
except ImportError:  # Python 2
    from urllib2 import HTTPError
from ckfw import utils as pyUtils
from ckfw import webResource as WebResource
from ckfw.cache import Cache


class CachedHttpError(Exception):
    """ A url that failed with an http error before (cached for the cache time) """


class DpSportschau(object):
    """
    Loads and parses the Sportschau api
    """

    CACHE_TIME = 3600
    CACHE_DIR = 'cache'
    NS = {'app': 'http://www.wdr.de/rss/1.0/modules/app/1.0/', 'mp': 'http://www.wdr.de/rss/1.0/modules/mp'}

    def __init__(self, pAddon):
        self._addon = pAddon
        self.logger = pAddon.createLogger('DpSportschau')
        self.abortHook = pAddon.getAbortHook()
        self.profilePath = pAddon.getAddonDataPath()
        self.kodiPG = pAddon.getProgressDialog()
        self._removeOldCache()
        self.cache = Cache(cacheTime=self.CACHE_TIME, subdir=self.CACHE_DIR, baseDir=self.profilePath)
        #
        self.apiUrlMenu = 'https://exporte.wdr.de/SportschauNextServer/menu'
        #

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

    def _loadUrl(self, pUrl, pAge=CACHE_TIME, pCacheHttpError=False):
        """
        The content of an url as text, from the cache if it is younger than pAge seconds.

        Args:
            pCacheHttpError(bool): remember a 4xx http error for pAge seconds
                (CachedHttpError instead of a new request)
        """
        self.logger.debug('load url {}', pUrl)
        cached = self.cache.get(pUrl, pAge)
        if isinstance(cached, dict):
            if 'httpError' in cached:
                raise CachedHttpError('HTTP Error {} (cached) for {}'.format(cached['httpError'], pUrl))
            if 'data' in cached:
                self.logger.debug('cache read is valid')
                return cached['data']
        try:
            dataString = WebResource.WebResource(self._addon, pUrl).retrieveAsString()
        except HTTPError as err:
            if pCacheHttpError and 400 <= err.code < 500:
                self.cache.set(pUrl, {'httpError': err.code})
            raise
        data = dataString.decode('utf-8')
        self.cache.set(pUrl, {'data': data})
        self.logger.debug('cache write {}', pUrl)
        return data

    def getRoot(self):
        self.logger.debug('getRoot')
        rs = []
        self.kodiPG.create()
        try:
            url = self.apiUrlMenu
            self.logger.debug('url {}', url)
            data = json.loads(self._loadUrl(url))
            rootItems = pyUtils.extractJsonValue(data, 'items')
            if rootItems:
                categoryItems = pyUtils.extractJsonValue(rootItems, 1, 'items') or []
                for item in categoryItems:
                    rs.append(self._processItem(item))
        except Exception as err:
            self.logger.error('getRoot {}', err)
            self.kodiPG.close()
            raise
        self.kodiPG.close()
        return rs

    def _processItem(self, pItem):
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
        self.logger.debug('getSub')
        rs = []
        self.kodiPG.create(30003)
        try:
            self.logger.debug('url {}', pUrl)
            data = json.loads(self._loadUrl(pUrl))
            subCategories = pyUtils.extractJsonValue(data, 'subCategories')
            if subCategories:
                for item in subCategories:
                    rs.append(self._processSubcategory(pyUtils.extractJsonValue(item, '_links', 'target')))
            #
            items = pyUtils.extractJsonValue(data, 'items')
            rs += self._processItemsTeasters(items)

        except Exception as err:
            self.logger.error('getSub {}', err)
            self.kodiPG.close()
            raise
        self.kodiPG.close()
        return rs

    def _processSubcategory(self, pItem):
        rs = {
            'name': pyUtils.extractJsonValue(pItem, 'title'),
            'type': 'C',
            'href': pyUtils.extractJsonValue(pItem, 'href')
            }
        return rs

    def _processTeaser(self, pItem):
        videoUrls = pyUtils.extractJsonValue(pItem, 'app', 'playerMediaCollection')
        jsonVideoElement = json.loads(videoUrls)
        rs = {
            'name': pyUtils.extractJsonValue(pItem, 'title'),
            'pubDate': (pyUtils.extractJsonValue(pItem, 'pubDate')/1000),
            'duration': int(pyUtils.extractJsonValue(pItem, 'app', 'duration')),
            'date': pyUtils.extractJsonValue(pItem, 'app', 'beitragszeit'),
            'type': 'P',
            'description': pyUtils.extractJsonValue(pItem, 'description'),
            'image': pyUtils.extractJsonValue(pItem, 'image', 'images', 0, 'imageUrl'),
            'href': self._extractVideo(jsonVideoElement)
            }
        return rs

    @staticmethod
    def _text(pTree, pPath):
        """ Text of the first element at pPath, None if missing """
        element = pTree.find(pPath, DpSportschau.NS)
        return element.text if element is not None else None

    def _processTopMediaType(self, pItem):
        avLink = pyUtils.extractJsonValue(pItem, 'app', 'avlink')
        # bytes: Python 2 cannot parse text with non-ascii characters
        tree = ET.ElementTree(ET.fromstring(self._loadUrl(avLink, pCacheHttpError=True).encode('utf-8')))
        jsonVideoElement = json.loads(self._text(tree, './/item/app:playerMediaCollection'))
        epoch = pyUtils.epoch_from_timestamp(self._text(tree, './/item/app:stand'), '%Y-%m-%dT%H:%M:%S %z')
        description = self._text(tree, './/item/description')
        if description is None:
            description = self._text(tree, './/channel/description')
        rs = {
            'name': self._text(tree, './/item/title'),
            'pubDate': epoch,
            'duration': int(self._text(tree, './/item/app:duration')),
            'date': epoch,
            'type': 'P',
            'description': description,
            'image': self._text(tree, './/item/mp:image/mp:data'),
            'href': self._extractVideo(jsonVideoElement)
            }
        return rs

    def getPage(self, pUrl):
        self.logger.debug('getPage')
        rs = []
        self.kodiPG.create()
        try:
            self.logger.debug('url {}', pUrl)
            data = json.loads(self._loadUrl(pUrl))
            simpleMenu = pyUtils.extractJsonValue(data, 'content', 'item', 0, '_links', 'news', 'href')
            #
            if simpleMenu:
                self.logger.debug('simpleMenu[0] url {}', simpleMenu)
                data = json.loads(self._loadUrl(simpleMenu))

            items = pyUtils.extractJsonValue(data, 'items')
            rs += self._processItemsTeasters(items)

        except Exception as err:
            self.logger.error('getPage {}', err)
            self.kodiPG.close()
            raise
        self.kodiPG.close()
        return rs

    def _processItemsTeasters(self, items):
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
                                tData = self._processTeaser(teaser)
                                tData['topTitle'] = topTitle
                                rs.append(tData)
                            elif topMediaType == 'video':
                                tData = self._processTopMediaType(teaser)
                                tData['topTitle'] = topTitle
                                rs.append(tData)
                        except Exception as err:
                            self.logger.error('getPage _processTeaser / _processTopMediaType {}', err)
        return rs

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
