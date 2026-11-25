import QtQuick
import QtQuick.Controls

Menu {
    id: commandMenu
    required property var controller
    required property var host
    objectName: "commandMenu"
    popupType: Popup.Item
    property var previousFocus: null
    readonly property var categories: {
        var result = [];
        var rows = controller ? controller.actions : [];
        rows.forEach(function(row) {
            if (result.indexOf(row.category) < 0) result.push(row.category);
        });
        return result;
    }
    onAboutToShow: previousFocus = host.activeFocusItem
    onClosed: Qt.callLater(function() {
        if (commandMenu.previousFocus && !commandMenu.host.dialogoAberto)
            commandMenu.previousFocus.forceActiveFocus();
    })
    Instantiator {
        model: commandMenu.categories
        delegate: Menu {
            id: categoryMenu
            required property string modelData
            title: modelData
            objectName: "commandCategory_" + modelData
            popupType: Popup.Item
            Instantiator {
                model: commandMenu.controller ? commandMenu.controller.actions.filter(function(row) {
                    return row.category === categoryMenu.modelData;
                }) : []
                delegate: MenuItem {
                    required property var modelData
                    objectName: "commandMenuItem_" + modelData.action
                    readonly property string reason: commandMenu.host.commandReason(modelData.action)
                    text: modelData.label + (modelData.shortcut ? "    " + modelData.shortcut : "")
                    enabled: reason === ""
                    checkable: commandMenu.host.commandCheckable(modelData.action)
                    checked: checkable && commandMenu.host.commandChecked(modelData.action)
                    Accessible.name: modelData.label
                    Accessible.description: reason || modelData.shortcut
                    ToolTip.text: reason
                    ToolTip.visible: hovered && reason !== ""
                    onTriggered: {
                        commandMenu.close();
                        commandMenu.host.executeCommand(modelData.action);
                    }
                }
                onObjectAdded: (index, object) => categoryMenu.insertItem(index, object)
                onObjectRemoved: (index, object) => categoryMenu.removeItem(object)
            }
        }
        onObjectAdded: (index, object) => {
            commandMenu.insertMenu(index, object);
            commandMenu.itemAt(index).objectName = "commandMenuCategoryItem_" + object.title;
        }
        onObjectRemoved: (index, object) => commandMenu.removeMenu(object)
    }
}
