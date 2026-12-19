"""
/***************************************************************************
 ReconstructLine
 QGIS tool to reconstruct linear features from points
                              -------------------
        begin                : 2015-03-23
        git sha              : $Format:%H$
        copyright            : (C) 2015 by NextGIS

        email                : info@nextgis.com
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""

import os.path

import numpy as np
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsSettings,
    QgsVectorLayer,
)
from qgis.gui import QgsAttributeDialog, QgsAttributeEditorContext
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QLocale,
    QSettings,
    Qt,
    QTranslator,
)
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QDialog

from reconstruct_line.about_dialog import AboutDialog
from reconstruct_line.connector import SOM1d
from reconstruct_line.mst import MST

CURR_PATH = os.path.dirname(__file__)


class ReconstructLine:
    """QGIS Plugin Implementation."""

    def __init__(self, iface):
        """Constructor.

        :param iface: An interface instance that will be passed to this class
            which provides the hook by which you can manipulate the QGIS
            application at run time.
        :type iface: QgsInterface
        """
        # Save reference to the QGIS interface
        self.iface = iface
        self.actions = []
        self.toolbar = None
        self._translator = None
        self._help_action = None

    def _install_translation(self):
        settings = QgsSettings()
        if settings.value(
            "locale/overrideFlag", defaultValue=False, type=bool
        ):
            locale = settings.value("locale/userLocale", "", type=str)
        else:
            locale = QLocale.system().name()
        locale_path = os.path.join(
            CURR_PATH, "i18n", f"ReconstructLine_{locale[:2]}.qm"
        )
        translator = QTranslator()
        if translator.load(locale_path):
            QCoreApplication.installTranslator(translator)
            self._translator = translator

    # noinspection PyMethodMayBeStatic
    def tr(self, message):
        """Get the translation for a string using Qt translation API.

        We implement this ourselves since we do not inherit QObject.

        :param message: String for translation.
        :type message: str, QString

        :returns: Translated version of message.
        :rtype: QString
        """
        # noinspection PyTypeChecker,PyArgumentList,PyCallByClass
        return QCoreApplication.translate("ReconstructLine", message)

    def add_action(
        self,
        icon,
        text,
        callback,
        enabled_flag=True,
        add_to_menu=True,
        add_to_toolbar=True,
        status_tip=None,
        whats_this=None,
        parent=None,
    ):
        """Add a toolbar icon to the toolbar.

        :param icon: Icon for this action.
        :type icon: QIcon

        :param text: Text that should be shown in menu items for this action.
        :type text: str

        :param callback: Function to be called when the action is triggered.
        :type callback: function

        :param enabled_flag: A flag indicating if the action should be enabled
            by default. Defaults to True.
        :type enabled_flag: bool

        :param add_to_menu: Flag indicating whether the action should also
            be added to the menu. Defaults to True.
        :type add_to_menu: bool

        :param add_to_toolbar: Flag indicating whether the action should also
            be added to the toolbar. Defaults to True.
        :type add_to_toolbar: bool

        :param status_tip: Optional text to show in a popup when mouse pointer
            hovers over the action.
        :type status_tip: str

        :param parent: Parent widget for the new action. Defaults None.
        :type parent: QWidget

        :param whats_this: Optional text to show in the status bar when the
            mouse pointer hovers over the action.

        :returns: The action that was created. Note that the action is also
            added to self.actions list.
        :rtype: QAction
        """

        action = QAction(icon, text, parent)
        action.triggered.connect(callback)
        action.setEnabled(enabled_flag)

        if status_tip is not None:
            action.setStatusTip(status_tip)

        if whats_this is not None:
            action.setWhatsThis(whats_this)

        if add_to_toolbar:
            self.toolbar.addAction(action)

        if add_to_menu:
            self.iface.addPluginToVectorMenu(self.menu, action)
        self.actions.append(action)
        return action

    def initGui(self):
        self._install_translation()
        self.menu = self.tr("&Reconstruct Line")
        self.toolbar = self.iface.addToolBar("ReconstructLine")
        self.toolbar.setObjectName("ReconstructLine")

        icon_path_copy = os.path.join(CURR_PATH, "icons/copy_points.png")
        icon_path_save = os.path.join(CURR_PATH, "icons/save_line.png")
        icon_path_method = os.path.join(CURR_PATH, "icons/save_mult_lines.png")
        logo = QIcon(
            os.path.join(CURR_PATH, "icons/reconstruct_line_logo.svg")
        )

        self._geom_buffer = None

        self.copy_action = self.add_action(
            QIcon(icon_path_copy),
            text=self.tr("Get points"),
            callback=self.copy_points,
            parent=self.iface.mainWindow(),
        )

        self.insert_one_action = self.add_action(
            QIcon(icon_path_save),
            text=self.tr("Insert line"),
            callback=self.insert_one_line,
            parent=self.iface.mainWindow(),
        )

        self.insert_mult_action = self.add_action(
            QIcon(icon_path_method),
            text=self.tr("Insert multiple lines"),
            callback=self.insert_mult_lines,
            parent=self.iface.mainWindow(),
        )

        self.action_about = self.add_action(
            QgsApplication.getThemeIcon("mActionPropertiesWidget.svg"),
            text=self.tr("About"),
            callback=self.about,
            add_to_toolbar=False,
            parent=self.iface.mainWindow(),
        )

        for menu_action in self.iface.vectorMenu().actions():
            submenu = menu_action.menu()
            if submenu is not None and self.action_about in submenu.actions():
                menu_action.setIcon(logo)
                menu_action.setIconVisibleInMenu(True)
                break

        self._help_action = QAction(
            logo, "ReconstructLine", self.iface.mainWindow()
        )
        self._help_action.triggered.connect(self.about)
        self.iface.pluginHelpMenu().addAction(self._help_action)

    def unload(self):
        """Remove the plugin's actions, toolbar and translation."""
        for action in self.actions:
            self.iface.removePluginVectorMenu(self.menu, action)
            self.toolbar.removeAction(action)
            action.deleteLater()
        self.actions.clear()

        if self._help_action is not None:
            self.iface.pluginHelpMenu().removeAction(self._help_action)
            self._help_action.deleteLater()
            self._help_action = None

        if self.toolbar is not None:
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None

        if self._translator is not None:
            QCoreApplication.removeTranslator(self._translator)
            self._translator = None

    def about(self):
        dialog = AboutDialog(__package__, self.iface.mainWindow())
        dialog.exec()
        dialog.deleteLater()

    def check_buttons_state(self, layer=None):
        layer = self.iface.activeLayer()

        if not isinstance(layer, QgsVectorLayer):
            self.copy_action.setDisabled(True)
            self.insert_one_action.setDisabled(True)
            self.insert_mult_action.setDisabled(True)
            return

        sel_feat_count = layer.selectedFeatureCount()
        geom_type = layer.geometryType()

        if sel_feat_count < 2 or geom_type != Qgis.GeometryType.Point:
            self.copy_action.setDisabled(True)
        else:
            self.copy_action.setEnabled(True)

        if (
            not layer.isEditable()
            or geom_type != Qgis.GeometryType.Line
            or not self._geom_buffer
        ):
            self.insert_one_action.setDisabled(True)
            self.insert_mult_action.setDisabled(True)
        else:
            self.insert_one_action.setEnabled(True)
            self.insert_mult_action.setEnabled(True)

    def copy_points(self):
        layer = self.iface.activeLayer()
        if (
            not isinstance(layer, QgsVectorLayer)
            or layer.geometryType() != Qgis.GeometryType.Point
        ):
            self.iface.messageBar().pushMessage(
                self.tr("ReconstructLine"),
                self.tr("No points! Choose point layer and select points!"),
                level=Qgis.MessageLevel.Warning,
                duration=5,
            )

            return

        if layer.selectedFeatureCount() < 2:
            self.iface.messageBar().pushMessage(
                self.tr("ReconstructLine"),
                self.tr("No points! Select two or more points in the layer!"),
                level=Qgis.MessageLevel.Warning,
                duration=5,
            )
            return

        self._geom_buffer = [
            feature.geometry().vertexAt(0)
            for feature in layer.selectedFeatures()
        ]

        self._srid = layer.crs()

        self.iface.messageBar().pushMessage(
            self.tr("ReconstructLine"),
            self.tr(
                "Points copied: %d. Use 'Insert line' on a new or existing line layer."
            )
            % len(self._geom_buffer),
            level=Qgis.MessageLevel.Info,
            duration=5,
        )

    def insert_one_line(self):
        self.insert_line("SOM")

    def insert_mult_lines(self):
        self.insert_line("MST")

    def insert_line(self, method):
        layer = self.iface.activeLayer()
        if (
            not isinstance(layer, QgsVectorLayer)
            or layer.geometryType() != Qgis.GeometryType.Line
        ):
            self.iface.messageBar().pushMessage(
                self.tr("ReconstructLine"),
                self.tr("Line can't be inserted! Select a line layer."),
                level=Qgis.MessageLevel.Warning,
                duration=5,
            )
            return

        if not layer.isEditable():
            self.iface.messageBar().pushMessage(
                self.tr("ReconstructLine"),
                self.tr("Line can't be inserted! Layer is not editable!"),
                level=Qgis.MessageLevel.Warning,
                duration=5,
            )
            return

        if not self._geom_buffer:
            self.iface.messageBar().pushMessage(
                self.tr("ReconstructLine"),
                self.tr("Line can't be inserted! Copy points first!"),
                level=Qgis.MessageLevel.Warning,
                duration=5,
            )
            return

        # show message
        self.iface.messageBar().clearWidgets()
        self.iface.messageBar().pushMessage(
            self.tr("ReconstructLine"),
            self.tr("Processing points. Please wait..."),
            level=Qgis.MessageLevel.Info,
        )
        QgsApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QgsApplication.processEvents()
        QgsApplication.processEvents()
        QgsApplication.processEvents()

        try:
            # Create line

            # QGS geoms to np
            points = [
                (in_geom.x(), in_geom.y()) for in_geom in self._geom_buffer
            ]
            data = np.array(points)

            # Make line

            if method == "MST":
                conn = MST(data)
                result = conn.connect()
            elif method == "SOM":
                som = SOM1d(data)
                result = som.connect()
            else:
                raise ValueError

            # np to QGS
            lines = []
            for line in result:
                lines.append(
                    [QgsPointXY(out_geom[0], out_geom[1]) for out_geom in line]
                )

            geom_list = []
            if layer.wkbType() == Qgis.WkbType.MultiLineString:
                for line in lines:
                    geom_list.append(QgsGeometry.fromPolylineXY(line))

            else:
                geom_list.append(QgsGeometry.fromMultiPolylineXY(lines))

            # Check crs and reproject
            target_crs = layer.crs()
            if target_crs.srsid() != self._srid.srsid():
                transf = QgsCoordinateTransform(
                    self._srid, target_crs, QgsProject.instance()
                )
                for geom in geom_list:
                    geom.transform(transf)

            # Insert feature(s)
            features = []
            for geom in geom_list:
                feat = QgsFeature()
                feat.setFields(layer.dataProvider().fields())
                feat.setGeometry(geom)
                features.append(feat)

        finally:
            QgsApplication.restoreOverrideCursor()

        suppress_form = QSettings().value(
            "/qgis/digitizing/disable_enter_attribute_values_dialog",
            type=bool,
            defaultValue=method == "MST",
        )

        if suppress_form:
            added_count = len(features) if layer.addFeatures(features) else 0
        else:
            added_count = 0
            for feature in features:
                dialog = QgsAttributeDialog(
                    layer, feature, False, self.iface.mainWindow()
                )
                dialog.setMode(QgsAttributeEditorContext.Mode.AddFeatureMode)
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    added_count += 1
                dialog.deleteLater()

        self.iface.messageBar().clearWidgets()
        if added_count:
            self.iface.messageBar().pushMessage(
                self.tr("ReconstructLine"),
                self.tr("Line segments added: %d") % added_count,
                level=Qgis.MessageLevel.Info,
            )
        else:
            self.iface.messageBar().pushMessage(
                self.tr("ReconstructLine"),
                self.tr("Line was not added"),
                level=Qgis.MessageLevel.Critical,
            )

        self.iface.mapCanvas().refresh()
